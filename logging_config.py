"""Configuração de logging. Importado por todos os outros módulos.

Chamar `load_dotenv()` aqui garante que LOG_FILE/LOG_LEVEL estejam
disponíveis independentemente da ordem de import.
"""
import os
import logging
import logging.handlers
import sys

from dotenv import load_dotenv

load_dotenv()

LOG_FILE = os.getenv("LOG_FILE", "bot.log")
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
LOG_FILE_LEVEL = os.getenv("LOG_FILE_LEVEL", LOG_LEVEL).upper()


class _ColorFormatter(logging.Formatter):
    """Pinta o nível no console; o arquivo usa formatter sem cor."""

    CORES = {
        "DEBUG": "\033[36m",
        "INFO": "\033[32m",
        "WARNING": "\033[33m",
        "ERROR": "\033[31m",
        "CRITICAL": "\033[1;41m",
    }
    RESET = "\033[0m"

    def format(self, record):
        cor = self.CORES.get(record.levelname, "")
        record.levelname_colorido = f"{cor}{record.levelname:<7}{self.RESET}"
        return super().format(record)


def _configurar() -> logging.Logger:
    _fmt_console = _ColorFormatter(
        "%(asctime)s %(levelname_colorido)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    _fmt_file = logging.Formatter(
        "%(asctime)s %(levelname)-7s %(name)s: %(message)s"
    )

    _console = logging.StreamHandler(sys.stdout)
    _console.setFormatter(_fmt_console)

    _file = logging.handlers.RotatingFileHandler(
        LOG_FILE, maxBytes=5 * 1024 * 1024, backupCount=5, encoding="utf-8"
    )
    _file.setFormatter(_fmt_file)

    _nivel_console = getattr(logging, LOG_LEVEL, logging.INFO)
    _nivel_arquivo = getattr(logging, LOG_FILE_LEVEL, logging.INFO)
    _console.setLevel(_nivel_console)
    _file.setLevel(_nivel_arquivo)

    logging.basicConfig(
        level=min(_nivel_console, _nivel_arquivo),
        handlers=[_console, _file],
        force=True,
    )
    for noisy in ("httpx", "httpcore", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    logger = logging.getLogger("bot")
    logger.info(
        "Log iniciado: arquivo=%s console=%s arquivo=%s",
        LOG_FILE, LOG_LEVEL, LOG_FILE_LEVEL,
    )
    return logger


log = _configurar()