"""Errores de la API: cada excepción conoce su código HTTP y su mensaje público."""

from __future__ import annotations

from typing import Any


class ApiError(Exception):
    """Error que se devuelve al cliente tal cual (sin detalles internos)."""

    status: int = 500
    code: str = "error_interno"
    message: str = "Error interno del servidor."

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
        details: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.message = message or type(self).message
        self.code = code or type(self).code
        self.details = details or {}
        self.headers = headers or {}
        super().__init__(self.message)


class BadRequest(ApiError):
    status = 400
    code = "peticion_invalida"
    message = "Petición inválida."


class Unauthorized(ApiError):
    status = 401
    code = "no_autenticado"
    message = "Sesión no válida o caducada."


class InvalidCredentials(Unauthorized):
    """Mismo mensaje para usuario inexistente y contraseña incorrecta."""

    code = "credenciales_invalidas"
    message = "Usuario o contraseña incorrectos."


class MethodNotAllowed(ApiError):
    status = 405
    code = "metodo_no_permitido"
    message = "Método no permitido."


class AccountLocked(ApiError):
    status = 423
    code = "cuenta_bloqueada"
    message = "Cuenta bloqueada temporalmente por demasiados intentos fallidos."


class InternalError(ApiError):
    """Error genérico para fallos no controlados."""
