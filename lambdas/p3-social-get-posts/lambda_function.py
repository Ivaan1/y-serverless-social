"""p3-social-get-posts · GET ?cursor= + Bearer → 200 {publicaciones[], siguiente_cursor}.

Solo las publicaciones del usuario del token, de la más reciente a la más
antigua, en páginas de 20. Cada adjunto se devuelve como URL prefirmada de
lectura de 5 minutos. Errores: 400 cursor no válido · 401.
"""

from __future__ import annotations

import base64
import binascii
import logging
from datetime import datetime, timedelta
from typing import Any

from common.auth import User, validate_session
from common.config import bucket_name, s3_client
from common.db import get_connection
from common.errors import BadRequest
from common.events import get_query_param
from common.responses import endpoint, ok

logger = logging.getLogger()
logger.setLevel(logging.INFO)

PAGE_SIZE = 20
MAX_CURSOR_LENGTH = 200
READ_URL_TTL = timedelta(minutes=5)

_SELECT_FIRST_PAGE = """
    SELECT id, texto, media_key, media_tipo, creado_en
      FROM publicaciones
     WHERE usuario_id = %s
     ORDER BY creado_en DESC, id DESC
     LIMIT %s
"""
# Sin comparar tuplas, para que MySQL use el índice (usuario_id, creado_en DESC, id DESC).
_SELECT_AFTER_CURSOR = """
    SELECT id, texto, media_key, media_tipo, creado_en
      FROM publicaciones
     WHERE usuario_id = %s
       AND (creado_en < %s OR (creado_en = %s AND id < %s))
     ORDER BY creado_en DESC, id DESC
     LIMIT %s
"""


# --- cursor opaco: base64url("<creado_en ISO>|<id>") -------------------------


def encode_cursor(creado_en: datetime, post_id: int) -> str:
    """Codifica la posición del último elemento de una página."""
    raw = f"{creado_en.isoformat(timespec='microseconds')}|{post_id}".encode()
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, int]:
    """Inverso de ``encode_cursor``; lanza ``BadRequest`` si el cursor no es válido."""
    try:
        if len(cursor) > MAX_CURSOR_LENGTH:
            raise ValueError
        padded = cursor + "=" * (-len(cursor) % 4)
        fecha, post_id = base64.urlsafe_b64decode(padded).decode("ascii").split("|")
        position = datetime.fromisoformat(fecha), int(post_id)
    except (ValueError, binascii.Error, UnicodeDecodeError) as exc:
        raise BadRequest("Cursor no válido.", code="cursor_invalido") from exc
    if position[0].tzinfo is not None or position[1] <= 0:
        raise BadRequest("Cursor no válido.", code="cursor_invalido")
    return position


# --- acceso a datos y serialización ---------------------------------------------


def fetch_posts(
    cur: Any, usuario_id: int, limit: int, before: tuple[datetime, int] | None
) -> list[dict[str, Any]]:
    """Publicaciones del usuario a partir de la posición ``before`` (o desde el principio)."""
    if before is None:
        cur.execute(_SELECT_FIRST_PAGE, (usuario_id, limit))
    else:
        creado_en, post_id = before
        cur.execute(_SELECT_AFTER_CURSOR, (usuario_id, creado_en, creado_en, post_id, limit))
    return list(cur.fetchall())


def presigned_read_url(client: Any, bucket: str, key: str) -> str:
    """URL prefirmada de lectura de corta duración."""
    return client.generate_presigned_url(
        "get_object",
        Params={"Bucket": bucket, "Key": key},
        ExpiresIn=int(READ_URL_TTL.total_seconds()),
    )


def serialize_post(row: dict[str, Any], s3: Any, bucket: str) -> dict[str, Any]:
    """Publicación para el cliente; la clave de S3 no se expone, solo la URL firmada."""
    media_key = row.get("media_key")
    return {
        "id": int(row["id"]),
        "texto": row["texto"],
        "media_tipo": row.get("media_tipo"),
        "media_url": presigned_read_url(s3, bucket, media_key) if media_key else None,
        "creado_en": row["creado_en"],
    }


# --- caso de uso --------------------------------------------------------------


def list_posts(
    conn: Any, s3: Any, bucket: str, user: User, cursor: str | None = None
) -> dict[str, Any]:
    """Página de publicaciones del usuario y cursor de la siguiente (o ``None``)."""
    before = decode_cursor(cursor) if cursor else None
    with conn.cursor() as cur:
        rows = fetch_posts(cur, user.id, PAGE_SIZE + 1, before)

    has_more = len(rows) > PAGE_SIZE
    rows = rows[:PAGE_SIZE]
    next_cursor = encode_cursor(rows[-1]["creado_en"], int(rows[-1]["id"])) if has_more else None
    return {
        "publicaciones": [serialize_post(r, s3, bucket) for r in rows],
        "siguiente_cursor": next_cursor,
    }


@endpoint("GET")
def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    conn = get_connection()
    user = validate_session(conn, event)
    result = list_posts(conn, s3_client(), bucket_name(), user, get_query_param(event, "cursor"))
    return ok(result)
