"""p3-social-upload-url · POST {tipo, tamano} + Bearer → 200 {url, campos, key, expira_en}.

Genera un POST prefirmado cuyas condiciones (Content-Type y content-length-range)
hace cumplir el propio S3. Errores: 400 tipo o tamaño no permitido · 401.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from common.auth import validate_session
from common.config import bucket_name, s3_client
from common.db import get_connection, utcnow
from common.errors import BadRequest
from common.events import get_json_body
from common.responses import endpoint, ok
from common.validation import MEDIA_RULES, MIB, MediaRule, build_media_key

logger = logging.getLogger()
logger.setLevel(logging.INFO)

UPLOAD_URL_TTL = timedelta(minutes=5)


def validate_upload_request(body: dict[str, Any]) -> MediaRule:
    """Valida el tipo y el tamaño declarados para la subida."""
    tipo = body.get("tipo")
    tamano = body.get("tamano")
    rule = MEDIA_RULES.get(tipo) if isinstance(tipo, str) else None
    if rule is None:
        raise BadRequest(
            "Tipo de archivo no permitido. Se admite JPEG, PNG, WebP o MP4.",
            code="tipo_no_permitido",
        )
    # bool es subclase de int: se excluye explícitamente.
    if not isinstance(tamano, int) or isinstance(tamano, bool) or tamano <= 0:
        raise BadRequest("Tamaño de archivo no válido.", code="tamano_invalido")
    if tamano > rule.max_bytes:
        raise BadRequest(
            f"El archivo supera el máximo de {rule.max_bytes // MIB} MiB para {rule.mime}.",
            code="tamano_excedido",
        )
    return rule


def create_upload(
    client: Any, bucket: str, usuario_id: int, rule: MediaRule, *, now: datetime | None = None
) -> dict[str, Any]:
    """POST prefirmado para ``users/<usuario_id>/<uuid>.<ext>``."""
    key = build_media_key(usuario_id, rule)
    post = client.generate_presigned_post(
        Bucket=bucket,
        Key=key,
        Fields={"Content-Type": rule.mime},
        Conditions=[
            {"Content-Type": rule.mime},
            ["content-length-range", 1, rule.max_bytes],
        ],
        ExpiresIn=int(UPLOAD_URL_TTL.total_seconds()),
    )
    expira_en = (now or utcnow()) + UPLOAD_URL_TTL
    return {"url": post["url"], "campos": post["fields"], "key": key, "expira_en": expira_en}


@endpoint("POST")
def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    user = validate_session(get_connection(), event)
    rule = validate_upload_request(get_json_body(event))
    upload = create_upload(s3_client(), bucket_name(), user.id, rule)
    logger.info("URL de subida generada: usuario_id=%s tipo=%s", user.id, rule.mime)
    return ok(upload)
