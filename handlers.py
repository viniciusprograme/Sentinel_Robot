"""Comandos (/cmd) e botões (callback) do bot."""
import asyncio
from typing import Optional

from telegram import Message, Update
from telegram.error import BadRequest
from telegram.ext import ContextTypes

from config import (
    ALLOWED,
    ALERT_CHAT_ID,
    ALERT_THREAD_HTTP,
    ALERT_THREAD_ZABBIX,
)
from keyboards import (
    TEXTO_MENU,
    TEXTO_AJUDA,
    teclado_principal,
    teclado_voltar,
)
from http_monitor import get_http_text, checar_todos
from zabbix import (
    get_status_text,
    get_eventos_text,
    log_erro_zabbix,
    msg_usuario_zabbix,
)
from notify import enviar


# ------------------------------------------------ Helpers comuns
def autorizado(update: Update) -> bool:
    chat = update.effective_chat
    return bool(ALLOWED) and chat is not None and chat.id in ALLOWED


def thread_id(update: Update) -> Optional[int]:
    """Retorna o ID do tópico (fórum) da mensagem, se houver."""
    msg = update.effective_message
    return getattr(msg, "message_thread_id", None) if msg else None


def _msg(update: Update) -> Message:
    """Garante que existe uma mensagem no update (evita Optional no Pylance)."""
    msg = update.effective_message
    if msg is None:
        raise RuntimeError("Update sem mensagem")
    return msg


def _chat_id(update: Update) -> Optional[int]:
    """Retorna o ID do chat de forma segura (pode ser None)."""
    chat = update.effective_chat
    return chat.id if chat is not None else None


async def negar(update: Update) -> None:
    """Avisa que o chat não está autorizado.

    Funciona tanto para mensagem normal (/cmd) quanto para callback (botão).
    """
    chat_id = _chat_id(update) or "desconhecido"
    texto = (
        "Chat não autorizado. Configure ALLOWED_CHAT_IDS no .env "
        f"para liberar comandos. ID: {chat_id}"
    )
    if update.callback_query is not None:
        await update.callback_query.answer(texto, show_alert=True)
    elif update.message is not None:
        await update.message.reply_text(
            texto, message_thread_id=thread_id(update)
        )


async def mostrar(query, texto: str, teclado) -> None:
    try:
        await query.edit_message_text(texto, reply_markup=teclado)
    except BadRequest as e:
        if "not modified" not in str(e).lower():
            raise


# ------------------------------------------------ Comandos
async def cmd_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not autorizado(update):
        await negar(update)
        return
    await _msg(update).reply_text(
        TEXTO_MENU,
        reply_markup=teclado_principal(),
        message_thread_id=thread_id(update),
    )


async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not autorizado(update):
        await negar(update)
        return
    try:
        texto = await asyncio.to_thread(get_status_text)
    except Exception as e:
        log_erro_zabbix("Consulta de status", e)
        texto = msg_usuario_zabbix(e)
    await _msg(update).reply_text(
        texto,
        reply_markup=teclado_voltar("status"),
        message_thread_id=thread_id(update),
    )


async def cmd_eventos(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not autorizado(update):
        await negar(update)
        return
    try:
        texto = await asyncio.to_thread(get_eventos_text)
    except Exception as e:
        log_erro_zabbix("Consulta de eventos", e)
        texto = msg_usuario_zabbix(e)
    await _msg(update).reply_text(
        texto,
        reply_markup=teclado_voltar("eventos"),
        message_thread_id=thread_id(update),
    )


async def cmd_links(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not autorizado(update):
        await negar(update)
        return
    await _msg(update).reply_text(
        get_http_text(),
        reply_markup=teclado_voltar("http_atualizar"),
        message_thread_id=thread_id(update),
    )


async def cmd_id(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = _chat_id(update)
    if chat_id is None:
        return
    await _msg(update).reply_text(
        f"ID deste chat: {chat_id}",
        message_thread_id=thread_id(update),
    )


async def cmd_thread(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = _chat_id(update) or "desconhecido"
    topico = thread_id(update)
    await _msg(update).reply_text(
        f"chat_id: {chat_id}\nmessage_thread_id: {topico}",
        message_thread_id=topico,
    )


async def cmd_ajuda(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not autorizado(update):
        await negar(update)
        return
    await _msg(update).reply_text(
        TEXTO_AJUDA,
        reply_markup=teclado_voltar(),
        message_thread_id=thread_id(update),
    )


async def cmd_chats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not autorizado(update):
        await negar(update)
        return

    atual = _chat_id(update)
    if atual is None:
        return
    chat_alertas = (
        f"{ALERT_CHAT_ID}  ← este chat"
        if ALERT_CHAT_ID == atual
        else str(ALERT_CHAT_ID or "(desativado)")
    )
    texto = (
        "🆔 Chats configurados\n\n"
        f"Este chat: {atual}\n\n"
        "📣 Chat de alertas (ALERT_CHAT_ID):\n"
        f"  {chat_alertas}\n"
        f"  Tópico Zabbix: "
        f"{'General' if ALERT_THREAD_ZABBIX in (None, 1) else ALERT_THREAD_ZABBIX}\n"
        f"  Tópico HTTP: "
        f"{'General' if ALERT_THREAD_HTTP in (None, 1) else ALERT_THREAD_HTTP}\n\n"
        "✅ Autorizados a usar comandos (ALLOWED_CHAT_IDS):\n"
        + (
            "\n".join(f"  • {cid}" for cid in sorted(ALLOWED))
            if ALLOWED
            else "  (nenhum; somente /id e /thread são públicos)"
        )
    )

    await _msg(update).reply_text(
        texto,
        message_thread_id=thread_id(update),
    )


async def cmd_testealerta(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    if not autorizado(update):
        await negar(update)
        return
    if ALERT_CHAT_ID is None:
        await _msg(update).reply_text(
            "Alertas desativados: configure ALERT_CHAT_ID no .env."
        )
        return

    zabbix_ok = await enviar(
        context.bot,
        ALERT_CHAT_ID,
        ALERT_THREAD_ZABBIX,
        "🧪 <b>Teste de alerta Zabbix</b>",
    )
    http_ok = await enviar(
        context.bot,
        ALERT_CHAT_ID,
        ALERT_THREAD_HTTP,
        "🧪 <b>Teste de alerta HTTP</b>",
    )
    await _msg(update).reply_text(
        "Teste enviado. Zabbix: "
        f"{'OK' if zabbix_ok else 'falhou'}; HTTP: "
        f"{'OK' if http_ok else 'falhou'}."
    )


# ------------------------------------------------ Botões
async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query is None:
        return
    await query.answer()
    if not autorizado(update):
        await negar(update)
        return

    acao = query.data or ""

    if acao == "menu":
        await mostrar(query, TEXTO_MENU, teclado_principal())

    elif acao == "status":
        await mostrar(query, "⏳ Consultando o Zabbix...", None)
        try:
            texto = await asyncio.to_thread(get_status_text)
        except Exception as e:
            log_erro_zabbix("Consulta de status", e)
            texto = msg_usuario_zabbix(e)
        await mostrar(query, texto, teclado_voltar("status"))

    elif acao == "eventos":
        await mostrar(query, "⏳ Consultando eventos...", None)
        try:
            texto = await asyncio.to_thread(get_eventos_text)
        except Exception as e:
            log_erro_zabbix("Consulta de eventos", e)
            texto = msg_usuario_zabbix(e)
        await mostrar(query, texto, teclado_voltar("eventos"))

    elif acao == "http":
        await mostrar(query, get_http_text(), teclado_voltar("http_atualizar"))

    elif acao == "http_atualizar":
        await mostrar(query, "⏳ Checando os links...", None)
        await checar_todos(context.application)
        await mostrar(query, get_http_text(), teclado_voltar("http_atualizar"))

    elif acao == "id":
        chat_id = _chat_id(update)
        if chat_id is None:
            return
        await mostrar(
            query,
            f"🆔 ID deste chat: {chat_id}",
            teclado_voltar(),
        )

    elif acao == "ajuda":
        await mostrar(query, TEXTO_AJUDA, teclado_voltar())