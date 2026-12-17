"""Envio centralizado de alertas para o supergrupo e seus tópicos."""
import asyncio
import logging
from datetime import timedelta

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
                if destino in _DESTINOS_COM_ERRO:
                    _DESTINOS_COM_ERRO.discard(destino)
                    log.info(
                        "Envio de alerta recuperado para chat=%s tópico=%s.",
                        destino[0], destino[1],
                    )
                break
            except RetryAfter as e:
                espera = (
                    e.retry_after.total_seconds()
                    if isinstance(e.retry_after, timedelta)
                    else float(e.retry_after)
                )
                if tentativa == 2:
                    log.error(
                        "Alerta para chat=%s tópico=%s falhou após 3 tentativas "
                        "por limite de envio (aguardo informado: %.1fs): %s",
                        destino[0], destino[1], espera, e,
                    )
                    return False
                log.warning(
                    "Limite de envio para chat=%s tópico=%s; "
                    "tentativa %s/3, aguardando %.1fs: %s",
                    destino[0], destino[1], tentativa + 1, espera, e,
                )
                await asyncio.sleep(espera)
            except (Forbidden, BadRequest) as e:
                if destino not in _DESTINOS_COM_ERRO:
                    _DESTINOS_COM_ERRO.add(destino)
                    log.error(
                        "Telegram rejeitou alerta para chat=%s tópico=%s "
                        "(%s); verifique o destino, o tópico e as permissões "
                        "do bot: %s",
                        destino[0], destino[1], type(e).__name__, e,
                    )
                return False
            except Exception:
                log.exception(
                    "Erro inesperado ao enviar alerta para chat=%s tópico=%s.",
                    destino[0], destino[1],
                )
                return False
    return True