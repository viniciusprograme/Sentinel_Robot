"""Teclados e textos estáticos da UI."""
from typing import Optional

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

TEXTO_MENU = "🤖 Monitoramento TI\n\nEscolha uma opção:"

TEXTO_AJUDA = (
    "❓ Ajuda\n\n"
    "/menu - abre o menu principal\n"
    "/status - resumo de problemas do Zabbix\n"
    "/eventos - últimos eventos do Zabbix (24h)\n"
    "/links - estado dos links HTTP\n"
    "/id - mostra o ID deste chat\n"
    "/thread - mostra o ID do tópico\n"
    "/testealerta - testa os tópicos de alerta\n"
    "/chats - lista os chats configurados no .env\n"
    "/ajuda - esta mensagem"
)


def teclado_principal() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("📊 Status Zabbix", callback_data="status")],
            [
                InlineKeyboardButton("🌐 Links HTTP", callback_data="http"),
                InlineKeyboardButton("🕒 Eventos", callback_data="eventos"),
            ],
            [
                InlineKeyboardButton("🆔 ID do chat", callback_data="id"),
                InlineKeyboardButton("❓ Ajuda", callback_data="ajuda"),
            ],
        ]
    )


def teclado_voltar(atualizar: Optional[str] = None) -> InlineKeyboardMarkup:
    linha = [InlineKeyboardButton("⬅️ Menu", callback_data="menu")]
    if atualizar: 
        linha.append(InlineKeyboardButton("🔄 Atualizar", callback_data=atualizar))
    return InlineKeyboardMarkup([linha])