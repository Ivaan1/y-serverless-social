"""p3-social-search-users · GET ?q= + Bearer → 200 {usuarios: [{username, siguiendo}]}.

Búsqueda por prefijo del nombre de usuario (sin distinguir mayúsculas), máximo
20 resultados en orden alfabético. Excluye al propio usuario e indica si ya lo sigue.
Errores: 400 búsqueda vacía o demasiado larga · 401.
"""

from __future__ import annotations

import logging
from typing import Any

from common.auth import User, validate_session
from common.db import get_connection
from common.errors import BadRequest
from common.events import get_query_param
from common.responses import endpoint, ok

logger = logging.getLogger()
logger.setLevel(logging.INFO)

MAX_RESULTS = 20
MAX_QUERY_LENGTH = 30  # Longitud máxima de un nombre de usuario
LIKE_ESCAPE = "!"

# ESCAPE '!' en lugar de '\': evita el doble escapado de la barra en MySQL.
_SEARCH_USERS = """
    SELECT u.username, s.seguidor_id IS NOT NULL AS siguiendo
      FROM usuarios u
      LEFT JOIN seguidores s ON s.seguidor_id = %s AND s.seguido_id = u.id
     WHERE u.username LIKE %s ESCAPE '!'
       AND u.id <> %s
     ORDER BY u.username
     LIMIT %s
"""


# --- validación -----------------------------------------------------------------


def validate_query(value: str | None) -> str:
    """Texto buscado, sin espacios ni ``@`` inicial; entre 1 y 30 caracteres."""
    text = (value or "").strip().removeprefix("@")
    if not text:
        raise BadRequest("Escribe al menos un carácter para buscar.", code="busqueda_invalida")
    if len(text) > MAX_QUERY_LENGTH:
        raise BadRequest(
            f"La búsqueda no puede superar los {MAX_QUERY_LENGTH} caracteres.",
            code="busqueda_invalida",
        )
    return text


def like_prefix(text: str) -> str:
    """Patrón LIKE de prefijo con los comodines del usuario (``%``, ``_``) escapados."""
    escaped = (
        text.replace(LIKE_ESCAPE, LIKE_ESCAPE * 2)
        .replace("%", LIKE_ESCAPE + "%")
        .replace("_", LIKE_ESCAPE + "_")
    )
    return escaped + "%"


# --- caso de uso --------------------------------------------------------------


def search_users(conn: Any, user: User, query: str) -> list[dict[str, Any]]:
    """Usuarios cuyo nombre empieza por ``query``, salvo el propio."""
    with conn.cursor() as cur:
        cur.execute(_SEARCH_USERS, (user.id, like_prefix(query), user.id, MAX_RESULTS))
        rows = cur.fetchall()
    return [{"username": r["username"], "siguiendo": bool(r["siguiendo"])} for r in rows]


@endpoint("GET")
def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    conn = get_connection()
    user = validate_session(conn, event)
    query = validate_query(get_query_param(event, "q"))
    return ok({"usuarios": search_users(conn, user, query)})
