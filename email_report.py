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


def _pdf_texto(texto: str) -> bytes:
    """Cria um PDF simples paginado em memória sem dependências externas."""
    linhas = []
    for linha in texto.splitlines() or ["Resumo HTTP"]:
        linha = linha.replace("<b>", "").replace("</b>", "")
        linha = linha.replace("&lt;", "<").replace("&gt;", ">")
        linha = linha.replace("&amp;", "&")
        while len(linha) > 95:
            ponto = linha.rfind(" ", 0, 96)
            if ponto < 40:
                ponto = 95
            linhas.append(linha[:ponto])
            linha = linha[ponto:].lstrip()
        linhas.append(linha)

    paginas = [linhas[i:i + 55] for i in range(0, len(linhas), 55)] or [[]]
    objetos = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids ["
        + b" ".join(
            f"{4 + indice * 2} 0 R".encode("ascii")
            for indice in range(len(paginas))
        )
        + f"] /Count {len(paginas)} >>".encode("ascii"),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for indice, pagina in enumerate(paginas):
        comandos = ["BT", "/F1 11 Tf", "50 790 Td", "14 TL"]
        for linha_num, linha in enumerate(pagina):
            codigo = linha.encode("cp1252", "replace").decode("latin-1")
            codigo = codigo.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            comandos.append(f"({codigo}) Tj")
            if linha_num < len(pagina) - 1:
                comandos.append("T*")
        comandos.append("ET")
        stream = "\n".join(comandos).encode("latin-1")
        objetos.extend(
            [
                (
                    b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
                    b"/Resources << /Font << /F1 3 0 R >> >> "
                    + f"/Contents {5 + indice * 2} 0 R >>".encode("ascii")
                ),
                b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n"
                + stream + b"\nendstream",
            ]
        )

    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for numero, objeto in enumerate(objetos, start=1):
        offsets.append(len(pdf))
        pdf.extend(f"{numero} 0 obj\n".encode("ascii"))
        pdf.extend(objeto)
        pdf.extend(b"\nendobj\n")

    xref = len(pdf)
    pdf.extend(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    pdf.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        pdf.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    pdf.extend(
        (
            f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\n"
            f"startxref\n{xref}\n%%EOF\n"
        ).encode("ascii")
    )
    return bytes(pdf)


async def enviar_pdf_email(
    texto: str,
    assunto: str,
    nome_pdf: str,
    corpo: str,
) -> bool:
    """Envia um relatório PDF; falhas não devem derrubar o monitor."""
    if not EMAIL_ENABLED:
        return False

    pdf = _pdf_texto(texto)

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
