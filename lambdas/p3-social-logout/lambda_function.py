"""p3-social-logout · POST + Bearer → 200 {revocada: true}.

Revocación efectiva de la sesión en el servidor (mejora opcional del enunciado):
rellena ``sesiones.revocado_en`` del token recibido, así que validate_session lo
rechaza aunque todavía no haya caducado. El frontend borra además el token de
sessionStorage, responda o no esta función.
Errores: 401 token ausente, inválido, caducado o ya revocado.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from common.auth import User, validate_session
from common.db import get_connection, utcnow
from common.events import get_bearer_token
from common.responses import endpoint, ok
from common.security import hash_token

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# usuario_id además del hash: solo se revoca una sesión del usuario del token.
# "revocado_en IS NULL" conserva la fecha de la primera revocación.
_REVOKE_SESSION = """
    UPDATE sesiones
       SET revocado_en = %s
     WHERE token_hash = %s
       AND usuario_id = %s
       AND revocado_en IS NULL
"""


def revoke_session(conn: Any, user: User, token: str, *, now: datetime | None = None) -> None:
    """Marca como revocada la sesión de ``token`` (solo se guarda su SHA-256)."""
    with conn.cursor() as cur:
        cur.execute(_REVOKE_SESSION, (now or utcnow(), hash_token(token), user.id))
    logger.info("Sesión revocada (usuario_id=%s)", user.id)


@endpoint("POST")
def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    conn = get_connection()
    user = validate_session(conn, event)
    revoke_session(conn, user, get_bearer_token(event))
    return ok({"revocada": True})
