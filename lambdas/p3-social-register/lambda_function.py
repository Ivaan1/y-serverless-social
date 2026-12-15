"""p3-social-register · POST {username, password} → 201 {usuario}.

Registro público (sin token). La contraseña se guarda con PBKDF2-HMAC-SHA256 y
sal aleatoria, igual que los usuarios del seed. No inicia sesión: el frontend
llama después a p3-social-login.
Errores: 400 usuario o contraseña con formato no válido · 409 usuario ya existente.
"""

from __future__ import annotations

import logging
from typing import Any

from common import security
from common.auth import User
from common.db import get_connection
from common.errors import ApiError, BadRequest
from common.events import get_json_body
from common.responses import endpoint, ok
from pymysql.err import IntegrityError

logger = logging.getLogger()
logger.setLevel(logging.INFO)

MIN_PASSWORD_LENGTH = 8
ER_DUP_ENTRY = 1062  # Código de MySQL para clave única duplicada

_INSERT_USER = """
    INSERT INTO usuarios (username, password_hash, salt, iteraciones) VALUES (%s, %s, %s, %s)
"""


class UsernameTaken(ApiError):
    status = 409
    code = "usuario_existente"
    message = "Ese nombre de usuario ya está en uso."


# --- validación -----------------------------------------------------------------


def validate_registration(body: dict[str, Any]) -> tuple[str, str]:
    """Usuario de 3-30 caracteres (letras, números, _) y contraseña de 8-128."""
    username = body.get("username")
    password = body.get("password")
    if not isinstance(username, str) or not security.USERNAME_RE.match(username):
        raise BadRequest(
            "El usuario debe tener entre 3 y 30 caracteres: letras, números o guion bajo.",
            code="usuario_invalido",
        )
    if (
        not isinstance(password, str)
        or not MIN_PASSWORD_LENGTH <= len(password) <= security.MAX_PASSWORD_LENGTH
    ):
        raise BadRequest(
            f"La contraseña debe tener entre {MIN_PASSWORD_LENGTH} y "
            f"{security.MAX_PASSWORD_LENGTH} caracteres.",
            code="contrasena_invalida",
        )
    return username, password


# --- caso de uso --------------------------------------------------------------


def register(conn: Any, username: str, password: str) -> User:
    """Crea el usuario; la UNIQUE de ``username`` resuelve las carreras entre registros.

    La colación es *case-insensitive*: ``Alice`` y ``alice`` son el mismo usuario.
    """
    hashed = security.hash_password(password)
    try:
        with conn.cursor() as cur:
            cur.execute(_INSERT_USER, (username, hashed.hash, hashed.salt, hashed.iterations))
            usuario_id = int(cur.lastrowid)
    except IntegrityError as err:
        if err.args and err.args[0] == ER_DUP_ENTRY:
            raise UsernameTaken() from err
        raise
    return User(usuario_id, username)


@endpoint("POST")
def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    username, password = validate_registration(get_json_body(event))
    user = register(get_connection(), username, password)
    logger.info("Usuario registrado: usuario_id=%s", user.id)
    return ok({"usuario": user.to_dict()}, status=201)
