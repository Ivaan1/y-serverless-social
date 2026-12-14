"""Reglas de los adjuntos, compartidas por upload-url (genera la clave) y create-post (la valida).

Las validaciones que usa una sola función (credenciales, texto, cursor…) están en
el ``lambda_function.py`` de esa función. La validación del frontend es solo de UX.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from typing import Any

from .errors import BadRequest

MIB = 1024 * 1024
MAX_KEY_LENGTH = 255


@dataclass(frozen=True)
class MediaRule:
    """Tipo de adjunto permitido: MIME, extensión de la clave y tamaño máximo."""

    mime: str
    extension: str
    max_bytes: int


MEDIA_RULES: dict[str, MediaRule] = {
    "image/jpeg": MediaRule("image/jpeg", "jpg", 10 * MIB),
    "image/png": MediaRule("image/png", "png", 10 * MIB),
    "image/webp": MediaRule("image/webp", "webp", 10 * MIB),
    "video/mp4": MediaRule("video/mp4", "mp4", 50 * MIB),
}
RULES_BY_EXTENSION: dict[str, MediaRule] = {r.extension: r for r in MEDIA_RULES.values()}

_KEY_RE = re.compile(r"^users/(\d+)/([0-9a-f]{32})\.(jpg|png|webp|mp4)$")


def build_media_key(usuario_id: int, rule: MediaRule) -> str:
    """Clave ``users/<usuario_id>/<uuid>.<ext>``: el prefijo identifica al propietario."""
    return f"users/{usuario_id}/{uuid.uuid4().hex}.{rule.extension}"


def parse_media_key(key: Any, usuario_id: int) -> MediaRule:
    """Comprueba el formato de la clave y que pertenece a ``usuario_id``."""
    if not isinstance(key, str) or len(key) > MAX_KEY_LENGTH:
        raise BadRequest("Adjunto no válido.", code="adjunto_invalido")
    match = _KEY_RE.match(key)
    if not match:
        raise BadRequest("Adjunto no válido.", code="adjunto_invalido")
    if int(match.group(1)) != usuario_id:
        raise BadRequest("El adjunto no pertenece al usuario.", code="adjunto_ajeno")
    return RULES_BY_EXTENSION[match.group(3)]
