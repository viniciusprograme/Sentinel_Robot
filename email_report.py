"""Geração e envio opcional do resumo HTTP em PDF por e-mail."""
import asyncio
import smtplib
from email.message import EmailMessage
from datetime import datetime

from config import (
    EMAIL_ENABLED,
    EMAIL_FROM,
    EMAIL_SMTP_HOST,
    EMAIL_SMTP_PASSWORD,
    EMAIL_SMTP_PORT_INT,
    EMAIL_SMTP_TLS,
    EMAIL_SMTP_USER,
    EMAIL_TO,
)
from logging_config import log

# Caminho A (sem dependências): from pdf_report import gerar_pdf
# Caminho B (WeasyPrint):      from pdf_report import gerar_pdf
from pdf_report import gerar_pdf


async def enviar_pdf_email(
    texto: str,
    assunto: str,
    nome_pdf: str,
    corpo: str,
) -> bool:
    """Envia um relatório PDF; falhas não devem derrubar o monitor."""
    if not EMAIL_ENABLED:
        return False

    pdf = gerar_pdf(texto)

    mensagem = EmailMessage()
    mensagem["From"] = EMAIL_FROM
    mensagem["To"] = ", ".join(
        endereco.strip()
        for endereco in EMAIL_TO.split(",")
        if endereco.strip()
    )
    mensagem["Subject"] = assunto
    mensagem.set_content(corpo)
    mensagem.add_attachment(
        pdf,
        maintype="application",
        subtype="pdf",
        filename=nome_pdf,
    )

    def _enviar() -> None:
        if EMAIL_SMTP_PORT_INT == 465:
            smtp = smtplib.SMTP_SSL(
                EMAIL_SMTP_HOST,
                EMAIL_SMTP_PORT_INT,
                timeout=30,
            )
            with smtp:
                smtp.login(EMAIL_SMTP_USER, EMAIL_SMTP_PASSWORD)
                smtp.send_message(mensagem)
        else:
            smtp = smtplib.SMTP(
                EMAIL_SMTP_HOST,
                EMAIL_SMTP_PORT_INT,
                timeout=30,
            )
            with smtp:
                if EMAIL_SMTP_TLS:
                    smtp.starttls()
                smtp.login(EMAIL_SMTP_USER, EMAIL_SMTP_PASSWORD)
                smtp.send_message(mensagem)

    try:
        await asyncio.to_thread(_enviar)
    except Exception:
        log.exception("Erro ao enviar relatório PDF por e-mail.")
        return False

    log.info(
        "Relatório PDF enviado por e-mail para %d destinatário(s).",
        len([item for item in EMAIL_TO.split(",") if item.strip()]),
    )
    return True


async def enviar_resumo_email(texto: str) -> bool:
    """Envia o resumo das transições HTTP da janela quieta."""
    agora = datetime.now()
    return await enviar_pdf_email(
        texto,
        f"Resumo do monitoramento HTTP - {agora:%d/%m/%Y}",
        f"resumo-http-{agora:%Y-%m-%d}.pdf",
        "Olá,\n\nSegue em anexo o resumo das transições HTTP da janela quieta.\n",
    )