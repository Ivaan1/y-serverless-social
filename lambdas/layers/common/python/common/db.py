"""Conexión a RDS MySQL con PyMySQL sobre TLS.

La conexión se guarda a nivel de módulo, fuera del handler, para reutilizarla
entre invocaciones del mismo entorno de ejecución de Lambda.

Todas las fechas son UTC: la conexión fija ``time_zone = '+00:00'`` y en Python
se usan datetimes *naive* que representan UTC (es lo que devuelve PyMySQL).
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

from .config import optional_env, require_env

# global-bundle.pem viaja en la capa p3-layer (se monta en /opt/python).
DEFAULT_CA_PATH = "/opt/python/global-bundle.pem"

_connection: Any = None


def _connect() -> Any:
    import pymysql  # Importación diferida: viene de la capa, no del runtime.
    from pymysql.cursors import DictCursor

    return pymysql.connect(
        host=require_env("DB_HOST"),
        port=int(optional_env("DB_PORT", "3306")),
        user=require_env("DB_USER"),
        password=require_env("DB_PASSWORD"),
        database=require_env("DB_NAME"),
        # Con "ca", PyMySQL exige certificado válido y comprueba el nombre del host.
        ssl={"ca": optional_env("DB_SSL_CA", DEFAULT_CA_PATH)},
        charset="utf8mb4",
        cursorclass=DictCursor,
        autocommit=True,
        connect_timeout=5,
        read_timeout=10,
        write_timeout=10,
        init_command="SET time_zone = '+00:00'",
    )


def get_connection() -> Any:
    """Devuelve la conexión del módulo, creándola o reconectando si hace falta."""
    global _connection
    if _connection is None:
        _connection = _connect()
    else:
        _connection.ping(reconnect=True)
    return _connection


@contextmanager
def transaction(conn: Any) -> Iterator[None]:
    """Ejecuta el bloque en una transacción: commit si termina bien, rollback si falla."""
    conn.begin()
    try:
        yield
    except BaseException:
        conn.rollback()
        raise
    conn.commit()


def utcnow() -> datetime:
    """Hora actual en UTC, sin tzinfo y truncada a milisegundos (``DATETIME(3)``)."""
    now = datetime.now(UTC).replace(tzinfo=None)
    return now.replace(microsecond=now.microsecond // 1000 * 1000)
