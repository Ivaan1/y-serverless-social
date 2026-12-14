"""Validación de sesiones: la usan validate-session, upload-url, create-post y get-posts.

La identidad del usuario sale siempre del token validado, nunca de un
``usuario_id`` enviado por el cliente.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from .db import utcnow
from .errors import Unauthorized
from .events import get_bearer_token
from .security import hash_token

_SELECT_SESSION = """
    SELECT s.usuario_id, s.expira_en, s.revocado_en, u.username
      FROM sesiones s
      JOIN usuarios u ON u.id = s.usuario_id
     WHERE s.token_hash = %s
"""


@dataclass(frozen=True)
class User:
    """Identidad del usuario autenticado."""

    id: int
    username: str

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "username": self.username}


def validate_session(conn: Any, event: dict[str, Any], *, now: datetime | None = None) -> User:
    """Devuelve el usuario del token ``Bearer`` o lanza ``Unauthorized`` (401).

    El token es válido si existe, no ha caducado y no está revocado. Se busca
    por su SHA-256, que es lo único que guarda la base de datos.
    """
    token = get_bearer_token(event)
    now = now or utcnow()
    with conn.cursor() as cur:
        cur.execute(_SELECT_SESSION, (hash_token(token),))
        row = cur.fetchone()
    if row is None or row["revocado_en"] is not None or row["expira_en"] <= now:
        raise Unauthorized()
    return User(int(row["usuario_id"]), str(row["username"]))
