"""p3-social-follow · POST|DELETE {username} + Bearer → 200 {username, siguiendo}.

POST sigue al usuario y DELETE deja de seguirlo. Ambas son idempotentes: seguir
a alguien que ya sigues o dejar de seguir a quien no sigues responde 200 igual.
Errores: 400 usuario no válido o uno mismo · 401 · 404 usuario inexistente.
"""

from __future__ import annotations

import logging
from typing import Any

from common import security
from common.auth import User, validate_session
from common.db import get_connection
from common.errors import ApiError, BadRequest, MethodNotAllowed
from common.events import get_json_body, get_method
from common.responses import endpoint, error_response, ok

logger = logging.getLogger()
logger.setLevel(logging.INFO)

_SELECT_TARGET = "SELECT id, username FROM usuarios WHERE username = %s"
# ON DUPLICATE KEY: seguir dos veces no falla (idempotente) y no oculta otros errores.
_INSERT_FOLLOW = """
    INSERT INTO seguidores (seguidor_id, seguido_id) VALUES (%s, %s)
    ON DUPLICATE KEY UPDATE seguidor_id = seguidor_id
"""
_DELETE_FOLLOW = "DELETE FROM seguidores WHERE seguidor_id = %s AND seguido_id = %s"


class UserNotFound(ApiError):
    status = 404
    code = "usuario_no_encontrado"
    message = "El usuario no existe."


# --- validación y acceso a datos ------------------------------------------------


def validate_target(body: dict[str, Any]) -> str:
    """Nombre del usuario al que seguir o dejar de seguir."""
    username = body.get("username")
    if not isinstance(username, str) or not security.USERNAME_RE.match(username):
        raise BadRequest("Usuario no válido.", code="usuario_invalido")
    return username


def resolve_target(cur: Any, user: User, username: str) -> dict[str, Any]:
    """Fila del usuario destino; no existe → 404, es uno mismo → 400."""
    cur.execute(_SELECT_TARGET, (username,))
    target = cur.fetchone()
    if target is None:
        raise UserNotFound()
    if int(target["id"]) == user.id:
        raise BadRequest("No puedes seguirte a ti mismo.", code="seguimiento_propio")
    return target


# --- casos de uso -------------------------------------------------------------


def follow(conn: Any, user: User, username: str) -> dict[str, Any]:
    with conn.cursor() as cur:
        target = resolve_target(cur, user, username)
        cur.execute(_INSERT_FOLLOW, (user.id, target["id"]))
    return {"username": target["username"], "siguiendo": True}


def unfollow(conn: Any, user: User, username: str) -> dict[str, Any]:
    with conn.cursor() as cur:
        target = resolve_target(cur, user, username)
        cur.execute(_DELETE_FOLLOW, (user.id, target["id"]))
    return {"username": target["username"], "siguiendo": False}


def _handle(event: dict[str, Any], action: Any) -> dict[str, Any]:
    conn = get_connection()
    user = validate_session(conn, event)
    result = action(conn, user, validate_target(get_json_body(event)))
    logger.info("Seguimiento: usuario_id=%s siguiendo=%s", user.id, result["siguiendo"])
    return ok(result)


@endpoint("POST")
def _handle_follow(event: dict[str, Any], context: Any) -> dict[str, Any]:
    return _handle(event, follow)


@endpoint("DELETE")
def _handle_unfollow(event: dict[str, Any], context: Any) -> dict[str, Any]:
    return _handle(event, unfollow)


_HANDLERS = {"POST": _handle_follow, "DELETE": _handle_unfollow}


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Despacha por método (``endpoint`` de la capa admite un único método)."""
    handler = _HANDLERS.get(get_method(event))
    if handler is None:
        return error_response(MethodNotAllowed(headers={"Allow": "POST, DELETE"}))
    return handler(event, context)
