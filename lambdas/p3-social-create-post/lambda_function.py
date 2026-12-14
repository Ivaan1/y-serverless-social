"""p3-social-create-post · POST {texto, media_key?} + Bearer → 201 {publicacion}.

Si hay adjunto se verifica en tres niveles: clave del usuario,
metadatos con ``head_object`` y firma del formato en los primeros bytes.
Errores: 400 texto vacío o > 1000, adjunto ajeno, inexistente o no válido · 401.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from botocore.exceptions import ClientError
from common.auth import User, validate_session
from common.config import bucket_name, s3_client
from common.db import get_connection, utcnow
from common.errors import BadRequest
from common.events import get_json_body
from common.responses import endpoint, ok
from common.validation import MediaRule, parse_media_key

logger = logging.getLogger()
logger.setLevel(logging.INFO)

MAX_POST_LENGTH = 1000
SNIFF_BYTES = 16

_INSERT_POST = """
    INSERT INTO publicaciones (usuario_id, texto, media_key, media_tipo, creado_en)
    VALUES (%s, %s, %s, %s, %s)
"""


# --- validación ---------------------------------------------------------------


def validate_post_text(value: Any) -> str:
    """Texto sin espacios en los extremos, entre 1 y 1000 caracteres."""
    if not isinstance(value, str):
        raise BadRequest("El texto es obligatorio.", code="texto_invalido")
    text = value.strip()
    if not text:
        raise BadRequest("El texto no puede estar vacío.", code="texto_invalido")
    if len(text) > MAX_POST_LENGTH:
        raise BadRequest(
            f"El texto no puede superar los {MAX_POST_LENGTH} caracteres.", code="texto_invalido"
        )
    return text


def sniff_mime(head: bytes) -> str | None:
    """Deduce el MIME real a partir de los primeros bytes del archivo."""
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head[4:8] == b"ftyp":
        return "video/mp4"
    return None


def _is_not_found(err: ClientError) -> bool:
    code = str(err.response.get("Error", {}).get("Code", ""))
    return code in {"404", "NoSuchKey", "NotFound"}


def verify_attachment(client: Any, bucket: str, key: Any, usuario_id: int) -> MediaRule:
    """Comprueba que el adjunto es del usuario, existe y su tipo, tamaño y contenido cuadran."""
    rule = parse_media_key(key, usuario_id)  # Un adjunto ajeno se rechaza sin consultar S3
    try:
        head = client.head_object(Bucket=bucket, Key=key)
    except ClientError as err:
        if _is_not_found(err):
            raise BadRequest("El adjunto no existe.", code="adjunto_inexistente") from err
        raise

    if head.get("ContentType") != rule.mime:
        raise BadRequest("El tipo del adjunto no coincide.", code="adjunto_invalido")
    size = int(head.get("ContentLength", 0))
    if not 0 < size <= rule.max_bytes:
        raise BadRequest("El tamaño del adjunto no está permitido.", code="adjunto_invalido")

    obj = client.get_object(Bucket=bucket, Key=key, Range=f"bytes=0-{SNIFF_BYTES - 1}")
    if sniff_mime(obj["Body"].read()) != rule.mime:
        raise BadRequest(
            "El contenido del adjunto no coincide con su tipo.", code="adjunto_invalido"
        )
    return rule


# --- caso de uso --------------------------------------------------------------


def create_post(
    conn: Any,
    s3: Any,
    bucket: str,
    user: User,
    body: dict[str, Any],
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Valida el texto y el adjunto opcional e inserta la publicación.

    La respuesta no incluye URL del adjunto: el frontend recarga el listado
    (get-posts), que es quien genera las URLs prefirmadas de lectura.
    """
    texto = validate_post_text(body.get("texto"))
    media_key = body.get("media_key")
    media_tipo = None
    if media_key is not None:
        media_tipo = verify_attachment(s3, bucket, media_key, user.id).mime

    creado_en = now or utcnow()
    with conn.cursor() as cur:
        cur.execute(_INSERT_POST, (user.id, texto, media_key, media_tipo, creado_en))
        post_id = int(cur.lastrowid)

    return {"id": post_id, "texto": texto, "media_tipo": media_tipo, "creado_en": creado_en}


@endpoint("POST")
def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    user = validate_session(get_connection(), event)
    body = get_json_body(event)
    post = create_post(get_connection(), s3_client(), bucket_name(), user, body)
    logger.info("Publicación creada: id=%s usuario_id=%s", post["id"], user.id)
    return ok({"publicacion": post}, status=201)
