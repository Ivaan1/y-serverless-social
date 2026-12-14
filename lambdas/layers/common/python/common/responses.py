"""Respuestas JSON homogéneas y decorador ``endpoint`` para los handlers.

Uso en ``lambda_function.py``::

    @endpoint("POST")
    def lambda_handler(event, context):
        ...
        return ok({...})

Las cabeceras CORS no se añaden aquí: las gestiona la configuración CORS de
cada URL de función (si se añadieran también aquí, se duplicarían).
"""

from __future__ import annotations

import functools
import json
import logging
from collections.abc import Callable
from datetime import datetime
from typing import Any

from .errors import ApiError, InternalError, MethodNotAllowed
from .events import get_method

logger = logging.getLogger(__name__)

BASE_HEADERS = {
    "Content-Type": "application/json; charset=utf-8",
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
}

Handler = Callable[[dict[str, Any], Any], dict[str, Any]]


def to_iso(value: datetime) -> str:
    """Serializa un datetime UTC *naive* como ISO 8601 con sufijo ``Z``."""
    return value.isoformat(timespec="milliseconds") + "Z"


def _json_default(value: Any) -> Any:
    if isinstance(value, datetime):
        return to_iso(value)
    raise TypeError(f"Tipo no serializable: {type(value).__name__}")


def json_response(
    status: int, body: dict[str, Any], headers: dict[str, str] | None = None
) -> dict[str, Any]:
    """Construye la respuesta en el formato que espera Lambda (payload 2.0)."""
    return {
        "statusCode": status,
        "headers": {**BASE_HEADERS, **(headers or {})},
        "body": json.dumps(body, ensure_ascii=False, default=_json_default),
    }


def ok(body: dict[str, Any], status: int = 200) -> dict[str, Any]:
    """Respuesta de éxito."""
    return json_response(status, body)


def error_response(err: ApiError) -> dict[str, Any]:
    """Respuesta de error: ``{"error": {"codigo", "mensaje", ...detalles}}``."""
    payload: dict[str, Any] = {"codigo": err.code, "mensaje": err.message, **err.details}
    return json_response(err.status, {"error": payload}, err.headers)


def endpoint(method: str) -> Callable[[Handler], Handler]:
    """Envuelve un handler que solo acepta ``method``.

    Convierte cualquier ``ApiError`` en su respuesta JSON. Cualquier otra
    excepción se registra y se devuelve como 500 genérico, sin detalles.
    """
    expected = method.upper()

    def decorator(func: Handler) -> Handler:
        @functools.wraps(func)
        def wrapper(event: dict[str, Any], context: Any) -> dict[str, Any]:
            try:
                if get_method(event) != expected:
                    raise MethodNotAllowed(headers={"Allow": expected})
                return func(event, context)
            except ApiError as err:
                logger.info("Petición rechazada: %s %s", err.status, err.code)
                return error_response(err)
            except Exception:
                logger.exception("Error no controlado")
                return error_response(InternalError())

        return wrapper

    return decorator
