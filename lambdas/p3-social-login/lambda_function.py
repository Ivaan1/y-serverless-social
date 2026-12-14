"""p3-social-login · POST {username, password} → 200 {token, expira_en, usuario}.

Errores: 400 datos inválidos · 401 credenciales incorrectas · 423 cuenta bloqueada.
Tras 3 fallos seguidos la cuenta queda bloqueada 5 minutos.
"""

from __future__ import annotations

import logging
import math
from datetime import datetime, timedelta
from typing import Any

from common import security
from common.auth import User
from common.db import get_connection, transaction, utcnow
from common.errors import AccountLocked, ApiError, BadRequest, InvalidCredentials
from common.events import get_json_body
from common.responses import endpoint, ok, to_iso

logger = logging.getLogger()
logger.setLevel(logging.INFO)

SESSION_TTL = timedelta(hours=1)
MAX_FAILED_ATTEMPTS = 3
LOCKOUT_DURATION = timedelta(minutes=5)

_SELECT_USER = """
    SELECT id, username, password_hash, salt, iteraciones,
           intentos_fallidos, bloqueado_hasta
      FROM usuarios
     WHERE username = %s
       FOR UPDATE
"""
_UPDATE_LOGIN_STATE = """
    UPDATE usuarios SET intentos_fallidos = %s, bloqueado_hasta = %s WHERE id = %s
"""
_INSERT_SESSION = """
    INSERT INTO sesiones (usuario_id, token_hash, creado_en, expira_en) VALUES (%s, %s, %s, %s)
"""


# --- validación de la petición ----------------------------------------------


def validate_credentials(body: dict[str, Any]) -> tuple[str, str]:
    """Comprueba el formato de ``username`` y ``password``."""
    username = body.get("username")
    password = body.get("password")
    if not isinstance(username, str) or not security.USERNAME_RE.match(username):
        raise BadRequest("Usuario o contraseña con formato no válido.")
    if not isinstance(password, str) or not 0 < len(password) <= security.MAX_PASSWORD_LENGTH:
        raise BadRequest("Usuario o contraseña con formato no válido.")
    return username, password


# --- reglas de bloqueo (funciones puras) ------------------------------------


def is_locked(bloqueado_hasta: datetime | None, now: datetime) -> bool:
    """La cuenta está bloqueada si el fin del bloqueo es posterior a ``now``."""
    return bloqueado_hasta is not None and bloqueado_hasta > now


def effective_failed_attempts(
    intentos: int, bloqueado_hasta: datetime | None, now: datetime
) -> int:
    """Intentos que cuentan: un bloqueo ya vencido deja el contador a cero."""
    if bloqueado_hasta is not None and bloqueado_hasta <= now:
        return 0
    return intentos


def next_failure_state(intentos: int, now: datetime) -> tuple[int, datetime | None]:
    """Estado tras un fallo: suma un intento y bloquea al llegar al máximo."""
    total = intentos + 1
    if total >= MAX_FAILED_ATTEMPTS:
        return total, now + LOCKOUT_DURATION
    return total, None


def locked_error(bloqueado_hasta: datetime, now: datetime) -> AccountLocked:
    """Error 423 con el fin del bloqueo y la cabecera ``Retry-After``."""
    seconds = max(1, math.ceil((bloqueado_hasta - now).total_seconds()))
    return AccountLocked(
        details={"bloqueado_hasta": to_iso(bloqueado_hasta)},
        headers={"Retry-After": str(seconds)},
    )


# --- acceso a datos -----------------------------------------------------------


def get_user(cur: Any, username: str) -> dict[str, Any] | None:
    """Usuario y su estado de bloqueo; bloquea la fila hasta el fin de la transacción."""
    cur.execute(_SELECT_USER, (username,))
    return cur.fetchone()


def set_login_state(cur: Any, usuario_id: int, intentos: int, hasta: datetime | None) -> None:
    cur.execute(_UPDATE_LOGIN_STATE, (intentos, hasta, usuario_id))


def insert_session(
    cur: Any, usuario_id: int, token_hash: str, creado_en: datetime, expira_en: datetime
) -> None:
    cur.execute(_INSERT_SESSION, (usuario_id, token_hash, creado_en, expira_en))


# --- caso de uso --------------------------------------------------------------


def attempt_login(cur: Any, username: str, password: str, now: datetime) -> dict | ApiError:
    """Lógica del login dentro de la transacción.

    Devuelve el error en lugar de lanzarlo para que el contador de intentos
    fallidos se confirme (commit) antes de responder 401/423.
    """
    user = get_user(cur, username)
    if user is None:
        security.burn_password_time(password)  # Mismo tiempo que con un usuario real
        return InvalidCredentials()

    if is_locked(user["bloqueado_hasta"], now):
        return locked_error(user["bloqueado_hasta"], now)

    valid = security.verify_password(
        password, bytes(user["password_hash"]), bytes(user["salt"]), int(user["iteraciones"])
    )
    if not valid:
        intentos = effective_failed_attempts(
            int(user["intentos_fallidos"]), user["bloqueado_hasta"], now
        )
        nuevos, hasta = next_failure_state(intentos, now)
        set_login_state(cur, user["id"], nuevos, hasta)
        logger.info("Login fallido: usuario_id=%s intentos=%s", user["id"], nuevos)
        return InvalidCredentials()

    set_login_state(cur, user["id"], 0, None)
    token = security.generate_token()
    expira_en = now + SESSION_TTL
    insert_session(cur, user["id"], security.hash_token(token), now, expira_en)
    logger.info("Login correcto: usuario_id=%s", user["id"])
    return {
        "token": token,
        "expira_en": expira_en,
        "usuario": User(int(user["id"]), str(user["username"])).to_dict(),
    }


def login(conn: Any, username: str, password: str, *, now: datetime | None = None) -> dict:
    """Verifica credenciales, aplica el bloqueo y crea una sesión de 1 h."""
    now = now or utcnow()
    with transaction(conn), conn.cursor() as cur:
        outcome = attempt_login(cur, username, password, now)
    if isinstance(outcome, ApiError):
        raise outcome
    return outcome


@endpoint("POST")
def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    username, password = validate_credentials(get_json_body(event))
    return ok(login(get_connection(), username, password))
