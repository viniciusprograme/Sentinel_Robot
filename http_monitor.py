"""Monitor de links HTTP + push de mudanças de estado."""
import asyncio
import html
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional

import requests
from telegram.ext import Application

from config import (
    LINKS,
    ALERT_CHAT_ID,
    ALERT_THREAD_HTTP,
    HTTP_ALERT_QUIET_START,
    HTTP_ALERT_QUIET_END,
    HTTP_TIMEOUT,
    HTTP_OK_ABAIXO_DE,
    CHECK_INTERVAL,
)
from logging_config import log
from notify import enviar
from email_report import enviar_resumo_email
from db import get_link_state, set_link_state

FALHAS_PARA_ALERTA = 1
SUCESSOS_PARA_RECUPERAR = 1

SESSION = requests.Session()
LOCK_CHECAGEM = asyncio.Lock()


@dataclass
class ResultadoLink:
    up: bool
    codigo: Optional[int]
    ms: Optional[int]
    erro: Optional[str]
    desde: datetime = field(default_factory=datetime.now)
    checado: datetime = field(default_factory=datetime.now)


ESTADO: dict[str, ResultadoLink] = {}
ULTIMA_CHECAGEM: Optional[datetime] = None
FALHAS_CONSECUTIVAS: dict[str, int] = {}
SUCESSOS_CONSECUTIVOS: dict[str, int] = {}
TRANSICOES_QUIETAS: list[dict] = []


def _restaurar_estados_salvos() -> None:
    global ULTIMA_CHECAGEM
    verificacoes = []

    for link in LINKS:
        nome = link["nome"]
        salvo = get_link_state(nome)
        if salvo is None:
            continue
        if salvo.url != link["url"]:
            log.info(
                "Estado salvo ignorado para %s: a URL configurada mudou.",
                nome,
            )
            continue

        agora = datetime.now()
        ESTADO[nome] = ResultadoLink(
            up=salvo.status,
            codigo=salvo.codigo,
            ms=salvo.ms,
            erro=salvo.erro,
            desde=salvo.ultima_mudanca,
            checado=salvo.ultima_verificacao or agora,
        )
        FALHAS_CONSECUTIVAS[nome] = salvo.falhas_consecutivas
        SUCESSOS_CONSECUTIVOS[nome] = 0
        if salvo.ultima_verificacao is not None:
            verificacoes.append(salvo.ultima_verificacao)

    if verificacoes:
        ULTIMA_CHECAGEM = max(verificacoes)
        log.info(
            "Restaurado estado persistido de %d link(s).", len(verificacoes)
        )


_restaurar_estados_salvos()


def em_janela_quieta(agora: Optional[datetime] = None) -> bool:
    """Retorna se o horário local está dentro da janela HTTP silenciosa."""
    if HTTP_ALERT_QUIET_START == HTTP_ALERT_QUIET_END:
        return False
    agora = agora or datetime.now().astimezone()
    horario = agora.time().replace(tzinfo=None)
    inicio = HTTP_ALERT_QUIET_START
    fim = HTTP_ALERT_QUIET_END
    if inicio < fim:
        return inicio <= horario < fim
    return horario >= inicio or horario < fim


def _segundos_ate_proxima_fronteira() -> float:
    """Calcula o próximo início/fim da janela pelo relógio local do sistema."""
    if HTTP_ALERT_QUIET_START == HTTP_ALERT_QUIET_END:
        return float(CHECK_INTERVAL)

    agora = datetime.now().astimezone()
    agora_local = agora.replace(tzinfo=None)
    limite = (
        HTTP_ALERT_QUIET_END
        if em_janela_quieta(agora)
        else HTTP_ALERT_QUIET_START
    )
    proxima = datetime.combine(agora_local.date(), limite)
    if proxima <= agora_local:
        proxima += timedelta(days=1)
    return max(1.0, (proxima - agora_local).total_seconds())


def _formatar_duracao(duracao: timedelta) -> str:
    segundos = int(duracao.total_seconds())
    horas, resto = divmod(segundos, 3600)
    minutos, segundos = divmod(resto, 60)
    partes = []
    if horas:
        partes.append(f"{horas} h")
    if minutos:
        partes.append(f"{minutos} min")
    partes.append(f"{segundos} s")
    return " ".join(partes)


def _registrar_transicao_quieta(mudanca: dict) -> None:
    atual: ResultadoLink = mudanca["atual"]
    TRANSICOES_QUIETAS.append(
        {
            "nome": str(mudanca["nome"]),
            "up": atual.up,
            "horario": datetime.now().astimezone(),
            "detalhe": (
                f"HTTP {atual.codigo}"
                if atual.codigo
                else str(atual.erro or "Erro desconhecido")
            ),
            "duracao_fora": mudanca.get("duracao_fora"),
        }
    )


def _texto_resumo_quieto() -> str:
    inicio = HTTP_ALERT_QUIET_START.strftime("%H:%M")
    fim = HTTP_ALERT_QUIET_END.strftime("%H:%M")
    linhas = [f"<b>Resumo HTTP da janela quieta ({inicio}–{fim})</b>", ""]
    if not TRANSICOES_QUIETAS:
        linhas.append("Nenhuma mudança de estado nos links HTTP neste período.")
        return "\n".join(linhas)

    for transicao in TRANSICOES_QUIETAS:
        nome = html.escape(transicao["nome"])
        horario = transicao["horario"].strftime("%d/%m %H:%M:%S")
        if transicao["up"]:
            duracao = _formatar_duracao(transicao["duracao_fora"])
            linhas.append(
                f"🟢 <b>{nome}</b> voltou · fora do ar por {duracao} · {horario}"
            )
        else:
            detalhe = html.escape(transicao["detalhe"])
            linhas.append(
                f"🔴 <b>{nome}</b> fora do ar · {detalhe} · {horario}"
            )
    return "\n".join(linhas)


async def _enviar_resumo_quieto(app: Application) -> None:
    texto = _texto_resumo_quieto()
    if ALERT_CHAT_ID is not None:
        await enviar(app.bot, ALERT_CHAT_ID, ALERT_THREAD_HTTP, texto)
    await enviar_resumo_email(texto)
    TRANSICOES_QUIETAS.clear()


_JANELA_QUIETA_ATIVA = em_janela_quieta()


# ------------------------------------------------ Checagem individual
def checar_link(link: dict) -> dict:
    """Faz uma checagem (bloqueante). Roda em thread via asyncio.to_thread."""
    timeout = link.get("timeout", HTTP_TIMEOUT)
    verify = link.get("ssl", True)
    inicio = time.monotonic()
    try:
        resp = SESSION.get(
            link["url"], timeout=timeout, verify=verify, stream=True
        )
        ms = int((time.monotonic() - inicio) * 1000)
        codigo = resp.status_code
        resp.close()
        if codigo < HTTP_OK_ABAIXO_DE:
            return {"up": True, "codigo": codigo, "ms": ms, "erro": None}
        return {"up": False, "codigo": codigo, "ms": ms, "erro": f"HTTP {codigo}"}
    except requests.exceptions.Timeout:
        erro = f"Timeout ({timeout}s)"
    except requests.exceptions.SSLError:
        erro = "Erro de certificado SSL"
    except requests.exceptions.ConnectionError:
        erro = "Falha de conexão/DNS"
    except Exception as e:
        erro = str(e)[:80] or type(e).__name__
    return {"up": False, "codigo": None, "ms": None, "erro": erro}


def registrar_resultado(nome: str, res: dict) -> Optional[dict]:
    """Guarda o estado confirmado após anti-flapping e retorna mudanças."""
    agora = datetime.now()
    anterior = ESTADO.get(nome)
    notificar = False

    if anterior is None:
        desde = agora
        confirmado = res
        FALHAS_CONSECUTIVAS[nome] = 0
        SUCESSOS_CONSECUTIVOS[nome] = 0
        log.info(
            "Link %s: primeira checagem -> %s",
            nome,
            "UP" if res["up"] else "DOWN",
        )
    else:
        confirmado = res
        if res["up"] == anterior.up:
            desde = anterior.desde
            FALHAS_CONSECUTIVAS[nome] = 0
            SUCESSOS_CONSECUTIVOS[nome] = 0
        else:
            if res["up"]:
                SUCESSOS_CONSECUTIVOS[nome] = (
                    SUCESSOS_CONSECUTIVOS.get(nome, 0) + 1
                )
                FALHAS_CONSECUTIVAS[nome] = 0
                atingiu_limite = (
                    SUCESSOS_CONSECUTIVOS[nome] >= SUCESSOS_PARA_RECUPERAR
                )
            else:
                FALHAS_CONSECUTIVAS[nome] = (
                    FALHAS_CONSECUTIVAS.get(nome, 0) + 1
                )
                SUCESSOS_CONSECUTIVOS[nome] = 0
                atingiu_limite = (
                    FALHAS_CONSECUTIVAS[nome] >= FALHAS_PARA_ALERTA
                )

            if atingiu_limite:
                desde = agora
                notificar = True
                log.warning(
                    "Link %s mudou: %s -> %s (%s)",
                    nome,
                    "UP" if anterior.up else "DOWN",
                    "UP" if res["up"] else "DOWN",
                    res["erro"] or f"HTTP {res['codigo']}",
                )
                FALHAS_CONSECUTIVAS[nome] = 0
                SUCESSOS_CONSECUTIVOS[nome] = 0
            else:
                desde = anterior.desde
                confirmado = {
                    "up": anterior.up,
                    "codigo": anterior.codigo,
                    "ms": anterior.ms,
                    "erro": anterior.erro,
                }

    ESTADO[nome] = ResultadoLink(
        up=confirmado["up"],
        codigo=confirmado["codigo"],
        ms=confirmado["ms"],
        erro=confirmado["erro"],
        desde=desde,
        checado=agora,
    )

    if notificar:
        mudanca = {"nome": nome, "atual": ESTADO[nome], "anterior": anterior}
        if ESTADO[nome].up and anterior is not None:
            mudanca["duracao_fora"] = agora - anterior.desde
        return mudanca
    return None


async def checar_um(link: dict) -> Optional[dict]:
    try:
        res = await asyncio.to_thread(checar_link, link)
    except Exception:
        log.exception("Erro inesperado ao checar %s", link["nome"])
        res = {
            "up": False, "codigo": None, "ms": None,
            "erro": "Erro inesperado",
        }
    mudanca = registrar_resultado(link["nome"], res)
    estado = ESTADO[link["nome"]]
    try:
        await asyncio.to_thread(
            set_link_state,
            link["nome"],
            link["url"],
            estado.up,
            FALHAS_CONSECUTIVAS[link["nome"]],
            estado.checado,
            estado.desde,
            estado.codigo,
            estado.ms,
            estado.erro,
        )
    except Exception:
        log.exception(
            "Não foi possível persistir o estado do link %s.", link["nome"]
        )
    return mudanca


# ------------------------------------------------ Notificação / loop
async def notificar(app: Application, mudanca: dict) -> None:
    atual: ResultadoLink = mudanca["atual"]
    nome = html.escape(str(mudanca["nome"]))
    horario = datetime.now().astimezone().strftime("%d/%m/%Y %H:%M:%S")
    if atual.up:
        tempo_fora = _formatar_duracao(mudanca["duracao_fora"])
        texto = (
            f"🟢 <b>{nome}</b> voltou\n"
            f"Ficou fora do ar: {tempo_fora}\n"
            f"Horário: {horario}"
        )
    else:
        detalhe = f"HTTP {atual.codigo}" if atual.codigo else atual.erro
        texto = (
            f"🔴 <b>{nome}</b> fora do ar\n"
            f"Detalhe: {html.escape(str(detalhe or 'Erro desconhecido'))}\n"
            f"Horário: {horario}"
        )

    if ALERT_CHAT_ID is not None:
        await enviar(app.bot, ALERT_CHAT_ID, ALERT_THREAD_HTTP, texto)


async def checar_todos(app: Application) -> None:
    """Checa todos os links em paralelo; notifica mudanças de estado."""
    global ULTIMA_CHECAGEM, _JANELA_QUIETA_ATIVA
    async with LOCK_CHECAGEM:
        mudancas = await asyncio.gather(*(checar_um(l) for l in LINKS))
        ULTIMA_CHECAGEM = datetime.now()

    quieta = em_janela_quieta()
    if quieta != _JANELA_QUIETA_ATIVA:
        _JANELA_QUIETA_ATIVA = quieta
        if quieta:
            TRANSICOES_QUIETAS.clear()
        else:
            await _enviar_resumo_quieto(app)

    for m in mudancas:
        if m:
            if quieta:
                _registrar_transicao_quieta(m)
                log.info(
                    "Transição HTTP de %s guardada para o resumo do fim "
                    "da janela quieta.",
                    m["nome"],
                )
            else:
                await notificar(app, m)


async def loop_monitor(app: Application) -> None:
    while True:
        try:
            await checar_todos(app)
        except Exception:
            log.exception("Erro no loop do monitor HTTP")
        await asyncio.sleep(
            min(CHECK_INTERVAL, _segundos_ate_proxima_fronteira())
        )


# ------------------------------------------------ View
def get_http_text() -> str:
    if not ESTADO:
        return (
            "🌐 Links HTTP\n\n"
            "⏳ A primeira checagem ainda está em andamento.\n"
            "Toque em 🔄 Atualizar em alguns segundos."
        )

    itens = [(l["nome"], ESTADO[l["nome"]]) for l in LINKS if l["nome"] in ESTADO]
    fora = [(n, r) for n, r in itens if not r.up]
    no_ar = [(n, r) for n, r in itens if r.up]

    lines = [
        "🌐 Links HTTP",
        "",
        f"✅ No ar: {len(no_ar)}   ❌ Fora: {len(fora)}",
    ]
    if ULTIMA_CHECAGEM:
        lines.append(
            f"Última checagem: {ULTIMA_CHECAGEM:%H:%M:%S} (a cada {CHECK_INTERVAL}s)"
        )
    lines.append("")

    for nome, r in fora + no_ar:
        desde = f"{r.desde:%d/%m %H:%M}"
        if r.up:
            lines.append(f"✅ {nome}")
            lines.append(f"    HTTP {r.codigo} · {r.ms} ms · no ar desde {desde}")
        else:
            lines.append(f"❌ {nome}")
            lines.append(f"    {r.erro} · fora desde {desde}")

    texto = "\n".join(lines)
    if len(texto) > 4000:
        texto = texto[:3950] + "\n…(lista cortada)"
    return texto