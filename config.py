import os
import json
from datetime import datetime, time

from dotenv import load_dotenv

load_dotenv()

from logging_config import log  # noqa: E402  (configura logging + exporta `log`)


def _parse_ids(var: str) -> set[int]:
    """Lê uma env var CSV de IDs e devolve um set de ints.

    Exemplo: "123,456" -> {123, 456}. Ignora itens vazios.
    """
    return {
        int(x.strip())
        for x in os.getenv(var, "").split(",")
        if x.strip()
    }


BOT_TOKEN = os.environ["BOT_TOKEN"]
ZABBIX_URL = os.environ["ZABBIX_URL"]
ZABBIX_API_TOKEN = os.environ["ZABBIX_API_TOKEN"]

def _parse_optional_id(var: str) -> int | None:
    valor = os.getenv(var, "").strip()
    if not valor:
        return None
    try:
        return int(valor)
    except ValueError:
        log.warning("%s inválido; valor deve ser um número inteiro.", var)
        return None


def _parse_horario(var: str, padrao: str) -> time:
    valor = os.getenv(var, padrao).strip()
    try:
        return datetime.strptime(valor, "%H:%M").time()
    except ValueError:
        log.warning("%s=%r inválido; usando %s.", var, valor, padrao)
        return datetime.strptime(padrao, "%H:%M").time()


ALERT_CHAT_ID = _parse_optional_id("ALERT_CHAT_ID")
ALERT_THREAD_ZABBIX = _parse_optional_id("ALERT_THREAD_ZABBIX")
ALERT_THREAD_HTTP = _parse_optional_id("ALERT_THREAD_HTTP")
if ALERT_CHAT_ID is None:
    log.warning("ALERT_CHAT_ID não configurado; alertas automáticos desativados.")

# Os horários seguem o fuso local do processo; o Docker define São Paulo.
HTTP_ALERT_QUIET_START = _parse_horario("HTTP_ALERT_QUIET_START", "22:00")
HTTP_ALERT_QUIET_END = _parse_horario("HTTP_ALERT_QUIET_END", "06:00")
if HTTP_ALERT_QUIET_START == HTTP_ALERT_QUIET_END:
    log.warning(
        "HTTP_ALERT_QUIET_START e HTTP_ALERT_QUIET_END são iguais; "
        "a janela quieta HTTP ficará desativada."
    )

# Configuração opcional de envio do resumo diário por e-mail.
EMAIL_REPORT_END_TIME = _parse_horario("EMAIL_REPORT_END_TIME", "18:00")
EMAIL_SMTP_HOST = os.getenv("EMAIL_SMTP_HOST", "").strip()
EMAIL_SMTP_PORT = os.getenv("EMAIL_SMTP_PORT", "587").strip()
EMAIL_SMTP_USER = os.getenv("EMAIL_SMTP_USER", "").strip()
EMAIL_SMTP_PASSWORD = os.getenv("EMAIL_SMTP_PASSWORD", "")
EMAIL_FROM = os.getenv("EMAIL_FROM", "").strip()
EMAIL_TO = os.getenv("EMAIL_TO", "").strip()
EMAIL_SMTP_TLS = os.getenv("EMAIL_SMTP_TLS", "true").strip().lower() in (
    "1", "true", "yes", "sim",
)
try:
    EMAIL_SMTP_PORT_INT = int(EMAIL_SMTP_PORT)
except ValueError:
    log.warning("EMAIL_SMTP_PORT=%r inválido; usando 587.", EMAIL_SMTP_PORT)
    EMAIL_SMTP_PORT_INT = 587

EMAIL_ENABLED = bool(
    EMAIL_SMTP_HOST
    and EMAIL_SMTP_USER
    and EMAIL_SMTP_PASSWORD
    and EMAIL_FROM
    and EMAIL_TO
)
if not EMAIL_ENABLED:
    log.warning(
        "Resumo por e-mail desativado: configure EMAIL_SMTP_HOST, "
        "EMAIL_SMTP_USER, EMAIL_SMTP_PASSWORD, EMAIL_FROM e EMAIL_TO."
    )

# Chats autorizados a usar os comandos do bot
ALLOWED = _parse_ids("ALLOWED_CHAT_IDS")

LINKS_FILE = os.environ["LINKS_FILE"]  # obrigatório

# Zabbix é opcional: se a URL estiver obviamente errada, o bot continua
# subindo e só avisa. O resto do bot funciona normalmente.
ZABBIX_URL_VALIDA = (
    ZABBIX_URL.startswith(("http://", "https://"))
    and not any(
        p in ZABBIX_URL.lower()
        for p in ("seu_zabbix", "your_zabbix", "example.com")
    )
)

if not ZABBIX_URL_VALIDA:
    log.warning(
        "ZABBIX_URL parece inválida (%r). Funcionalidades do Zabbix "
        "vão falhar; o resto do bot funciona normalmente.",
        ZABBIX_URL,
    )

SEVERITIES = {
    "5": "🔴 Disaster",
    "4": "🟠 High",
    "3": "🟡 Average",
    "2": "🔵 Warning",
    "1": "⚪ Information",
    "0": "⚫ Not classified",
}

# Monitor HTTP
CHECK_INTERVAL = 600
HTTP_TIMEOUT = 10
HTTP_OK_ABAIXO_DE = 400

# Views/push do Zabbix
EVENTOS_HORAS = 24
EVENTOS_LIMITE = 15
EVENTOS_POLL_INTERVAL = 60
NOTIFICAR_SEVERIDADE_MINIMA = 3


# --------------------------------------------------- Carregamento de links
def _validar_links(links: list) -> list:
    """Valida e normaliza a lista. Levanta SystemExit com mensagem clara."""
    if not isinstance(links, list) or not links:
        raise SystemExit("LINKS: precisa ser uma lista não vazia.")

    nomes = set()
    for i, l in enumerate(links):
        ctx = f"LINKS[{i}]"
        if not isinstance(l, dict):
            raise SystemExit(f"{ctx}: precisa ser um objeto.")
        nome = l.get("nome")
        url = l.get("url")
        if not isinstance(nome, str) or not nome.strip():
            raise SystemExit(f"{ctx}: 'nome' é obrigatório e deve ser string.")
        if not isinstance(url, str) or not url.startswith(("http://", "https://")):
            raise SystemExit(f"{ctx} ({nome}): 'url' precisa começar com http(s)://")
        if nome in nomes:
            raise SystemExit(f"{ctx}: nome duplicado: {nome!r}")
        nomes.add(nome)
        if "timeout" in l and not isinstance(l["timeout"], (int, float)):
            raise SystemExit(f"{ctx} ({nome}): 'timeout' deve ser número.")
        if "ssl" in l and not isinstance(l["ssl"], bool):
            raise SystemExit(f"{ctx} ({nome}): 'ssl' deve ser true/false.")
    return links


def _carregar_links() -> list:
    try:
        with open(LINKS_FILE, encoding="utf-8") as f:
            dados = json.load(f)
    except FileNotFoundError:
        raise SystemExit(f"LINKS_FILE={LINKS_FILE!r} não existe.")
    except json.JSONDecodeError as e:
        raise SystemExit(f"LINKS_FILE={LINKS_FILE!r}: JSON inválido ({e}).")

    log.info("Carregados %d links de %s", len(dados), LINKS_FILE)
    return _validar_links(dados)


LINKS = _carregar_links()