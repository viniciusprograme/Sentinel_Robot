"""Agendamento e composição dos relatórios diários e semanais por e-mail."""
import asyncio
from datetime import datetime, timedelta

from telegram.ext import Application

from config import EMAIL_ENABLED, EMAIL_REPORT_END_TIME
from email_report import enviar_pdf_email
from http_monitor import get_http_text
from logging_config import log
from zabbix import (
    get_eventos_text,
    get_status_text,
    log_erro_zabbix,
    msg_usuario_zabbix,
)


def _proximo_envio(agora: datetime) -> tuple[datetime, bool]:
    """Retorna o próximo horário de relatório e se ele é também semanal."""
    candidatos = []
    for dias_adiante in range(8):
        data = agora.date() + timedelta(days=dias_adiante)
        horario = datetime.combine(data, EMAIL_REPORT_END_TIME)
        if horario <= agora:
            continue
        semanal = data.weekday() == 4
        candidatos.append((horario, semanal))
    return min(candidatos, key=lambda candidato: candidato[0])


def _montar_relatorio(titulo: str, horas: int) -> str:
    agora = datetime.now().astimezone()
    linhas = [
        titulo,
        f"Gerado em: {agora:%d/%m/%Y %H:%M}",
        f"Período de eventos: últimas {horas} horas",
        "",
        "STATUS DO ZABBIX",
    ]

    try:
        linhas.append(get_status_text())
    except Exception as erro:
        log_erro_zabbix("Relatório agendado - status", erro)
        linhas.append(msg_usuario_zabbix(erro))

    linhas.extend(["", "EVENTOS DO ZABBIX"])
    try:
        linhas.append(get_eventos_text(horas=horas, limite=10))
    except Exception as erro:
        log_erro_zabbix("Relatório agendado - eventos", erro)
        linhas.append(msg_usuario_zabbix(erro))

    linhas.extend(["", "ESTADO DOS LINKS HTTP", get_http_text()])
    return "\n".join(linhas)


async def _enviar_relatorio(
    titulo: str,
    horas: int,
    nome_arquivo: str,
    assunto: str,
) -> None:
    agora = datetime.now().astimezone()
    texto = await asyncio.to_thread(_montar_relatorio, titulo, horas)
    enviado = await enviar_pdf_email(
        texto,
        f"{assunto} - {agora:%d/%m/%Y}",
        nome_arquivo.format(data=agora.strftime("%Y-%m-%d")),
        "Olá,\n\nSegue em anexo o relatório do monitoramento.\n",
    )
    if not enviado:
        log.warning("O relatório %s não foi enviado por e-mail.", assunto)


async def _tentar_enviar_relatorio(
    titulo: str,
    horas: int,
    nome_arquivo: str,
    assunto: str,
) -> None:
    try:
        await _enviar_relatorio(titulo, horas, nome_arquivo, assunto)
    except Exception:
        log.exception("Erro ao gerar ou enviar o relatório %s.", assunto)


async def loop_relatorios(app: Application) -> None:
    """Envia o relatório diário e, às sextas, também o resumo semanal."""
    if not EMAIL_ENABLED:
        log.info("Relatórios agendados desativados: e-mail não configurado.")
        return

    while True:
        agora = datetime.now()
        proximo, semanal = _proximo_envio(agora)
        await asyncio.sleep(max(1, (proximo - agora).total_seconds()))

        agora = datetime.now()
        if agora.date() != proximo.date():
            continue

        await _tentar_enviar_relatorio(
            "Relatório diário do monitoramento",
            24,
            "relatorio-diario-{data}.pdf",
            "Relatório diário do monitoramento",
        )
        if semanal:
            await _tentar_enviar_relatorio(
                "Resumo semanal do monitoramento (últimos 7 dias)",
                168,
                "resumo-semanal-{data}.pdf",
                "Resumo semanal do monitoramento",
            )
