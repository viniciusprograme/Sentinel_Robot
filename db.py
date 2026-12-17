"""Persistência SQLite do baseline Zabbix e do estado dos links HTTP."""
import os
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Generator


DB_PATH = Path(
    os.getenv("DB_PATH", "./data/bot.db").strip() or "./data/bot.db"
).expanduser()
SQLITE_TIMEOUT_SECONDS = 10


@dataclass(frozen=True)
class EstadoLinkSalvo:
    nome: str
    url: str
    status: bool
    falhas_consecutivas: int
    ultima_verificacao: datetime | None
    ultima_mudanca: datetime
    codigo: int | None
    ms: int | None
    erro: str | None


@contextmanager
def _conexao() -> Generator[sqlite3.Connection, None, None]:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conexao = sqlite3.connect(
        DB_PATH,
        timeout=SQLITE_TIMEOUT_SECONDS,
    )
    conexao.row_factory = sqlite3.Row
    try:
        conexao.execute(
            f"PRAGMA busy_timeout = {SQLITE_TIMEOUT_SECONDS * 1000}"
        )
        yield conexao
        conexao.commit()
    except BaseException:
        conexao.rollback()
        raise
    finally:
        conexao.close()


def init_db() -> None:
    """Cria o banco e suas tabelas se ainda não existirem."""
    with _conexao() as conexao:
        conexao.execute("PRAGMA journal_mode = WAL")
        conexao.execute(
            """
            CREATE TABLE IF NOT EXISTS app_state (
                chave TEXT PRIMARY KEY,
                valor TEXT NOT NULL
            )
            """
        )
        conexao.execute(
            """
            CREATE TABLE IF NOT EXISTS link_state (
                nome TEXT PRIMARY KEY,
                url TEXT NOT NULL,
                status INTEGER NOT NULL CHECK (status IN (0, 1)),
                falhas_consecutivas INTEGER NOT NULL DEFAULT 0
                    CHECK (falhas_consecutivas >= 0),
                ultima_verificacao TEXT,
                ultima_mudanca TEXT NOT NULL,
                codigo INTEGER,
                ms INTEGER,
                erro TEXT
            )
            """
        )


def get_zabbix_baseline() -> str | None:
    with _conexao() as conexao:
        linha = conexao.execute(
            "SELECT valor FROM app_state WHERE chave = ?",
            ("zabbix_ultimo_eventid",),
        ).fetchone()
    return linha["valor"] if linha else None


def set_zabbix_baseline(eventid: str) -> None:
    with _conexao() as conexao:
        conexao.execute(
            """
            INSERT INTO app_state (chave, valor)
            VALUES (?, ?)
            ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor
            """,
            ("zabbix_ultimo_eventid", str(eventid)),
        )


def get_link_state(nome: str) -> EstadoLinkSalvo | None:
    with _conexao() as conexao:
        linha = conexao.execute(
            "SELECT * FROM link_state WHERE nome = ?",
            (nome,),
        ).fetchone()
    if linha is None:
        return None

    return EstadoLinkSalvo(
        nome=linha["nome"],
        url=linha["url"],
        status=bool(linha["status"]),
        falhas_consecutivas=linha["falhas_consecutivas"],
        ultima_verificacao=(
            datetime.fromisoformat(linha["ultima_verificacao"])
            if linha["ultima_verificacao"]
            else None
        ),
        ultima_mudanca=datetime.fromisoformat(linha["ultima_mudanca"]),
        codigo=linha["codigo"],
        ms=linha["ms"],
        erro=linha["erro"],
    )


def set_link_state(
    nome: str,
    url: str,
    status: bool,
    falhas_consecutivas: int,
    ultima_verificacao: datetime | None,
    ultima_mudanca: datetime,
    codigo: int | None,
    ms: int | None,
    erro: str | None,
) -> None:
    with _conexao() as conexao:
        conexao.execute(
            """
            INSERT INTO link_state (
                nome, url, status, falhas_consecutivas,
                ultima_verificacao, ultima_mudanca, codigo, ms, erro
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(nome) DO UPDATE SET
                url = excluded.url,
                status = excluded.status,
                falhas_consecutivas = excluded.falhas_consecutivas,
                ultima_verificacao = excluded.ultima_verificacao,
                ultima_mudanca = excluded.ultima_mudanca,
                codigo = excluded.codigo,
                ms = excluded.ms,
                erro = excluded.erro
            """,
            (
                nome,
                url,
                int(status),
                falhas_consecutivas,
                ultima_verificacao.isoformat() if ultima_verificacao else None,
                ultima_mudanca.isoformat(),
                codigo,
                ms,
                erro,
            ),
        )


init_db()
