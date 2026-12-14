"""Parsing del evento de una URL de función (payload 2.0).

Referencia: cabeceras en minúsculas, método en ``requestContext.http.method`` y
cuerpo opcionalmente en base64 (``isBase64Encoded``).
"""

from __future__ import annotations

import base64
import binascii
import json
import re
from typing import Any

from .errors import BadRequest, Unauthorized

MAX_BODY_BYTES = 64 * 1024
_BEARER_RE = re.compile(r"^Bearer +([A-Za-z0-9_-]{20,128})$", re.IGNORECASE)


def get_method(event: dict[str, Any]) -> str:
    """Método HTTP en mayúsculas (cadena vacía si no viene)."""
    http = (event.get("requestContext") or {}).get("http") or {}
    return str(http.get("method", "")).upper()


def get_header(event: dict[str, Any], name: str) -> str | None:
    """Valor de una cabecera, sin distinguir mayúsculas."""
    wanted = name.lower()
    for key, value in (event.get("headers") or {}).items():
        if key.lower() == wanted:
            return value
    return None


def get_query_param(event: dict[str, Any], name: str) -> str | None:
    """Parámetro de la query string, o ``None``."""
    return (event.get("queryStringParameters") or {}).get(name)


def get_json_body(event: dict[str, Any]) -> dict[str, Any]:
    """Decodifica el cuerpo como objeto JSON o lanza ``BadRequest``."""
    raw = event.get("body")
    if not raw:
        raise BadRequest("Falta el cuerpo de la petición.")

    if event.get("isBase64Encoded"):
        try:
            data = base64.b64decode(raw, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise BadRequest("Cuerpo en base64 no válido.") from exc
    else:
        data = raw.encode("utf-8")

    if len(data) > MAX_BODY_BYTES:
        raise BadRequest("El cuerpo de la petición es demasiado grande.")

    try:
        body = json.loads(data)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BadRequest("El cuerpo debe ser JSON válido.") from exc

    if not isinstance(body, dict):
        raise BadRequest("El cuerpo debe ser un objeto JSON.")
    return body


def get_bearer_token(event: dict[str, Any]) -> str:
    """Extrae el token de ``Authorization: Bearer <token>`` o lanza ``Unauthorized``."""
    header = get_header(event, "authorization")
    if not header:
        raise Unauthorized("Falta el token de sesión.")
    match = _BEARER_RE.match(header.strip())
    if not match:
        raise Unauthorized()
    return match.group(1)
