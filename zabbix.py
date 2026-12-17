"""Cliente Zabbix, views (status/eventos) e push de novos problemas."""
import asyncio
import html
import time
from datetime import datetime
from typing import Optional
from notify import enviar

import requests
from telegram.ext import Application

from config import (
    ZABBIX_URL,
    ZABBIX_API_TOKEN,
    ZABBIX_URL_VALIDA,
    SEVERITIES,
    ALERT_CHAT_ID,
    ALERT_THREAD_ZABBIX,
    EVENTOS_HORAS,
    EVENTOS_LIMITE,
    EVENTOS_POLL_INTERVAL,
    NOTIFICAR_SEVERIDADE_MINIMA,
)
from logging_config import log
from db import get_zabbix_baseline, set_zabbix_baseline


# ------------------------------------------------ Helpers de erro
def _resumir_erro_zabbix(e: Exception) -> str:
    """Extrai a mensagem útil de erros do requests/urllib3, sem stack."""
    txt = str(e)
    if "with url:" in txt:
        trecho = txt.split("with url:", 1)[1]
        if ")" in trecho:
            trecho = trecho.split(")", 1)[0]
        return trecho.strip()[:160]
    if "NameResolutionError" in txt or "getaddrinfo failed" in txt:
        return "DNS não resolve o host do Zabbix"
    return txt[:160]


def log_erro_zabbix(contexto: str, e: Exception) -> None:
    """Loga erro de Zabbix em formato curto; traceback só para não esperados."""
    if isinstance(e, requests.exceptions.Timeout):
        log.error("%s: timeout ao contatar o Zabbix", contexto)
    elif isinstance(e, requests.exceptions.ConnectionError):
        log.error(
            "%s: Zabbix inacessível (%s)",
            contexto, _resumir_erro_zabbix(e),
        )
    elif isinstance(e, requests.exceptions.HTTPError):
        status = e.response.status_code if e.response is not None else "?"
        log.error("%s: Zabbix devolveu HTTP %s", contexto, status)
    elif isinstance(e, RuntimeError):
        log.error("%s: erro retornado pelo Zabbix: %s", contexto, e)
    else:
        log.exception("%s: erro inesperado", contexto)


def msg_usuario_zabbix(e: Exception) -> str:
    """Mensagem curta para o chat quando a consulta ao Zabbix falha."""
    if isinstance(e, requests.exceptions.Timeout):
        return "❌ Zabbix demorou demais para responder."
    if isinstance(e, requests.exceptions.ConnectionError):
        return "❌ Zabbix inacessível. Verifique a rede/VPN."
    if isinstance(e, requests.exceptions.HTTPError):
        status = e.response.status_code if e.response is not None else "?"
        return f"❌ Zabbix retornou HTTP {status}."
    if isinstance(e, RuntimeError):
        return f"❌ Zabbix: {e}"
    return f"❌ Erro ao consultar o Zabbix: {type(e).__name__}"


# ------------------------------------------------ API
def zabbix_call(method: str, params: dict):
    resp = requests.post(
        ZABBIX_URL,
        json={"jsonrpc": "2.0", "method": method, "params": params, "id": 1},
        headers={
            "Content-Type": "application/json-rpc",
            "Authorization": f"Bearer {ZABBIX_API_TOKEN}",
        },
        timeout=15,
    )
    resp.raise_for_status()
    data = resp.json()
    if "error" in data:
        raise RuntimeError(data["error"].get("data", data["error"]))
    return data["result"]


# ------------------------------------------------ Views
def get_status_text() -> str:
    problems = zabbix_call(
        "problem.get",
        {
            "output": ["eventid", "name", "severity"],
            "recent": False,
            "suppressed": False,
        },
    )
    counts = {k: 0 for k in SEVERITIES}
    for p in problems:
        counts[p["severity"]] += 1

    lines = ["📊 Resumo de problemas do Zabbix", ""]
    for sev in ["5", "4", "3", "2", "1", "0"]:
        lines.append(f"{SEVERITIES[sev]}: {counts[sev]}")
    lines.append("")
    lines.append(f"Total: {len(problems)}")

    graves = sorted(
        (p for p in problems if p["severity"] in ("4", "5")),
        key=lambda p: int(p["severity"]),
        reverse=True,
    )[:5]
    if graves:
        lines.append("")
        lines.append("Mais críticos:")
        for p in graves:
            lines.append(f"• {p['name']}")
    return "\n".join(lines)


def get_eventos_text(horas: int = EVENTOS_HORAS, limite: int = EVENTOS_LIMITE) -> str:
    """Lista os eventos de trigger mais recentes do Zabbix.

    Inclui aberturas (value=1) e resoluções (value=0) — a view /eventos
    serve para o usuário *ver o histórico*, mesmo que o push avise só de
    aberturas.
    """
    time_from = int(time.time()) - horas * 3600
    eventos = zabbix_call(
        "event.get",
        {
            "output": [
                "eventid", "clock", "name", "severity", "value", "acknowledged",
            ],
            "time_from": time_from,
            "source": 0,
            "sortfield": ["clock"],
            "sortorder": "DESC",
            "limit": limite,
            "selectHosts": ["host"],
        },
    )

    if not eventos:
        return f"🕒 Eventos (últimas {horas}h)\n\n✅ Nenhum evento no período."

    lines = [
        f"🕒 Eventos (últimas {horas}h) — {len(eventos)} mais recentes",
        "",
    ]
    for ev in eventos:
        quando = datetime.fromtimestamp(int(ev["clock"]))
        sev = SEVERITIES.get(ev["severity"], "❔")
        resolvido = ev["value"] == "0"
        status = "✅ Resolvido" if resolvido else "🔴 Em problema"
        ack = " · 👀 Reconhecido" if ev.get("acknowledged") == "1" else ""

        hosts = ev.get("hosts") or []
        nomes_hosts = [h.get("host", "?") for h in hosts]
        if len(nomes_hosts) > 2:
            host_txt = ", ".join(nomes_hosts[:2]) + f" +{len(nomes_hosts) - 2}"
        elif nomes_hosts:
            host_txt = ", ".join(nomes_hosts)
        else:
            host_txt = "—"

        lines.append(f"{sev} {quando:%d/%m %H:%M} · {status}{ack}")
        lines.append(f"    {ev['name']}")
        lines.append(f"    Host: {host_txt}")
        lines.append("")

    texto = "\n".join(lines).rstrip()
    if len(texto) > 4000:
        texto = texto[:3950] + "\n…(lista cortada)"
    return texto


# ------------------------------------------------ Push de novos problemas
ULTIMO_EVENTID: str = get_zabbix_baseline() or "0"


def inicializar_eventos() -> None:
    """Restaura o baseline salvo ou inicializa com o maior eventid atual."""
    global ULTIMO_EVENTID
    baseline_salvo = get_zabbix_baseline()
    if baseline_salvo is not None:
        ULTIMO_EVENTID = baseline_salvo
        log.info("Zabbix push: baseline restaurado eventid=%s", ULTIMO_EVENTID)
        return

    eventos = zabbix_call(
        "event.get",
        {
            "output": ["eventid"],
            "source": 0,
            "sortfield": ["eventid"],
            "sortorder": "DESC",
            "limit": 1,
        },
    )
    if eventos:
        ULTIMO_EVENTID = eventos[0]["eventid"]
    set_zabbix_baseline(ULTIMO_EVENTID)
    log.info("Zabbix push: baseline eventid=%s", ULTIMO_EVENTID)


def buscar_novos_problemas() -> list[dict]:
    eventos = zabbix_call(
        "event.get",
        {
            "output": ["eventid", "clock", "name", "severity", "value"],
            "source": 0,
            "value": 1,
            "sortfield": ["clock", "eventid"],
            "sortorder": "DESC",
            "limit": 100,
        },
    )
    novos = [e for e in eventos if int(e["eventid"]) > int(ULTIMO_EVENTID)]
    if len(eventos) == 100 and len(novos) == 100:
        log.warning(
            "Zabbix push: >100 problemas novos entre polls; alguns foram perdidos"
        )
    novos.sort(key=lambda e: (int(e["clock"]), int(e["eventid"])))
    return novos


def formatar_problema(ev: dict) -> Optional[str]:
    severity = ev["severity"]
    if int(severity) < NOTIFICAR_SEVERIDADE_MINIMA:
        return None
    return (
        f"🚨 <b>NOVO PROBLEMA</b>\n"
        f"{SEVERITIES.get(severity, '❔')}\n"
        f"{html.escape(str(ev['name']))}"
    )


async def _atualizar_baseline(eventid: str) -> None:
    global ULTIMO_EVENTID
    if int(eventid) <= int(ULTIMO_EVENTID):
        return
    await asyncio.to_thread(set_zabbix_baseline, eventid)
    ULTIMO_EVENTID = eventid


async def checar_novos_problemas(app: Application) -> None:
    try:
        novos = await asyncio.to_thread(buscar_novos_problemas)
    except Exception as e:
        log_erro_zabbix("Busca de novos problemas", e)
        return

    for ev in novos:
        texto = formatar_problema(ev)
        if texto is None:
            await _atualizar_baseline(ev["eventid"])
            continue

        log.info(
            "Push Zabbix: eventid=%s severity=%s name=%s",
            ev["eventid"], ev["severity"], ev["name"],
        )
        if ALERT_CHAT_ID is None:
            await _atualizar_baseline(ev["eventid"])
            continue

        enviado = await enviar(
            app.bot, ALERT_CHAT_ID, ALERT_THREAD_ZABBIX, texto
        )
        if not enviado:
            break
        await _atualizar_baseline(ev["eventid"])


async def loop_eventos(app: Application) -> None:
    if not ZABBIX_URL_VALIDA:
        log.info("Loop de eventos desativado (ZABBIX_URL inválida).")
        return
    while True:
        try:
            await checar_novos_problemas(app)
        except Exception:
            log.exception("Erro no loop de eventos Zabbix")
        await asyncio.sleep(EVENTOS_POLL_INTERVAL)