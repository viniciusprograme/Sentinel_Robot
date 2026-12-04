"""Entrypoint: monta o Application, registra handlers e inicia os loops."""
import asyncio
import logging
from typing import Optional

import urllib3
from telegram import BotCommand
from telegram.error import NetworkError
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
)

from config import BOT_TOKEN, LINKS, ZABBIX_URL_VALIDA
from logging_config import log
from http_monitor import loop_monitor
from scheduled_reports import loop_relatorios
from zabbix import (
    inicializar_eventos,
    loop_eventos,
    log_erro_zabbix,
)
from handlers import (
    cmd_menu,
    cmd_status,
    cmd_eventos,
    cmd_links,
    cmd_id,
    cmd_ajuda,
    cmd_chats,
    cmd_thread,
    cmd_testealerta,
    on_button,
)

logging.getLogger("httpx").setLevel(logging.WARNING)


async def post_init(app: Application) -> None:
    await app.bot.set_my_commands(
        [
            BotCommand("menu", "Abrir o menu principal"),
            BotCommand("status", "Resumo de problemas do Zabbix"),
            BotCommand("eventos", "Últimos eventos do Zabbix (24h)"),
            BotCommand("links", "Estado dos links HTTP"),
            BotCommand("id", "Mostrar o ID do chat"),
            BotCommand("thread", "Mostrar o ID do tópico"),
            BotCommand("testealerta", "Testar alertas por tópico"),
            BotCommand("chats", "Chats configurados no .env"),
            BotCommand("ajuda", "Ajuda"),
        ]
    )

    if ZABBIX_URL_VALIDA:
        try:
            await asyncio.to_thread(inicializar_eventos)
        except Exception as e:
            log_erro_zabbix("Baseline de eventos", e)

    app.bot_data["monitor"] = asyncio.create_task(loop_monitor(app))
    app.bot_data["eventos"] = asyncio.create_task(loop_eventos(app))
    app.bot_data["relatorios"] = asyncio.create_task(loop_relatorios(app))


async def post_shutdown(app: Application) -> None:
    for chave in ("monitor", "eventos", "relatorios"):
        tarefa: Optional[asyncio.Task] = app.bot_data.get(chave)
        if tarefa:
            tarefa.cancel()
            try:
                await tarefa
            except asyncio.CancelledError:
                pass


async def on_error(update: object, context) -> None:
    if context.error is None:
        log.error("Handler de erro recebeu uma exceção vazia.")
        return
    if isinstance(context.error, NetworkError):
        log.warning(
            "Falha transitória de rede com o Telegram (%s); "
            "o polling tentará reconectar.",
            type(context.error).__name__,
        )
        return
    try:
        raise context.error
    except Exception:
        log.exception("Exceção não tratada pelo bot.")


def main() -> None:
    if any(l.get("ssl") is False for l in LINKS):
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

    app = (
        ApplicationBuilder()
        .token(BOT_TOKEN)
        .get_updates_connect_timeout(15)
        .get_updates_read_timeout(30)
        .post_init(post_init)
        .post_shutdown(post_shutdown)
        .build()
    )
    app.add_handler(CommandHandler(["start", "menu"], cmd_menu))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(CommandHandler("eventos", cmd_eventos))
    app.add_handler(CommandHandler("links", cmd_links))
    app.add_handler(CommandHandler("id", cmd_id))
    app.add_handler(CommandHandler("thread", cmd_thread))
    app.add_handler(CommandHandler("testealerta", cmd_testealerta))
    app.add_handler(CommandHandler("ajuda", cmd_ajuda))
    app.add_handler(CommandHandler("chats", cmd_chats))
    app.add_handler(CallbackQueryHandler(on_button))
    app.add_error_handler(on_error)
    app.run_polling(poll_interval=1.0, timeout=20)


if __name__ == "__main__":
    main()