"""Envio centralizado de alertas para o supergrupo e seus tópicos."""
import asyncio
import logging

from telegram import LinkPreviewOptions
from telegram.error import BadRequest, Forbidden, RetryAfter

log = logging.getLogger(__name__)
_DESTINOS_COM_ERRO = set()
LIMITE_MENSAGEM = 4000


def _dividir_por_linhas(texto: str) -> list[str]:
    """Agrupa linhas sem separar tags HTML no meio."""
    partes = []
    atual = ""
    for linha in texto.splitlines(keepends=True):
        if atual and len(atual) + len(linha) > LIMITE_MENSAGEM:
            partes.append(atual)
            atual = ""
        atual += linha
    if atual or not partes:
        partes.append(atual)
    return partes


async def enviar(bot, chat_id: int, thread_id: int | None, texto: str) -> bool:
    """Envia texto HTML, dividindo por linhas e tratando erros do Telegram."""
    destino = (chat_id, None if thread_id in (None, 1) else thread_id)
    for parte in _dividir_por_linhas(texto):
        argumentos = {
            "chat_id": chat_id,
            "text": parte,
            "parse_mode": "HTML",
            "link_preview_options": LinkPreviewOptions(is_disabled=True),
        }
        if destino[1] is not None:
            argumentos["message_thread_id"] = destino[1]

        for tentativa in range(3):
            try:
                await bot.send_message(**argumentos)
                break
            except RetryAfter as e:
                if tentativa == 2:
                    log.error(
                        "Alerta para chat=%s tópico=%s falhou após 3 tentativas "
                        "por limite de envio.",
                        destino[0], destino[1],
                    )
                    return False
                await asyncio.sleep(float(e.retry_after))
            except (Forbidden, BadRequest) as e:
                if destino not in _DESTINOS_COM_ERRO:
                    _DESTINOS_COM_ERRO.add(destino)
                    log.error(
                        "Alerta não enviado para chat=%s tópico=%s; "
                        "verifique ALERT_CHAT_ID e o tópico configurado: %s",
                        destino[0], destino[1], e,
                    )
                return False
            except Exception:
                log.exception(
                    "Erro inesperado ao enviar alerta para chat=%s tópico=%s.",
                    destino[0], destino[1],
                )
                return False
    return True