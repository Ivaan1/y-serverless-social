"""Primitivas criptográficas: contraseñas con PBKDF2 y tokens de sesión."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import unicodedata
from dataclasses import dataclass

# Política de credenciales: la comparten el login y scripts/crear_usuario.py.
USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,30}$")
MAX_PASSWORD_LENGTH = 128

PBKDF2_ALGORITHM = "sha256"
DEFAULT_ITERATIONS = 600_000  # Referencia OWASP para PBKDF2-HMAC-SHA256
SALT_BYTES = 16
TOKEN_BYTES = 32


@dataclass(frozen=True)
class PasswordHash:
    """Resultado de derivar una contraseña: lo que se guarda en ``usuarios``."""

    hash: bytes
    salt: bytes
    iterations: int


def _derive(password: str, salt: bytes, iterations: int) -> bytes:
    # NFC: la misma contraseña escrita con distintas composiciones Unicode da el mismo hash.
    normalized = unicodedata.normalize("NFC", password).encode("utf-8")
    return hashlib.pbkdf2_hmac(PBKDF2_ALGORITHM, normalized, salt, iterations)


def hash_password(
    password: str, *, salt: bytes | None = None, iterations: int = DEFAULT_ITERATIONS
) -> PasswordHash:
    """Deriva la contraseña con PBKDF2-HMAC-SHA256 y una sal aleatoria de 16 bytes."""
    if iterations < 1:
        raise ValueError("El número de iteraciones debe ser positivo")
    if salt is None:
        salt = secrets.token_bytes(SALT_BYTES)
    return PasswordHash(_derive(password, salt, iterations), salt, iterations)


def verify_password(password: str, expected: bytes, salt: bytes, iterations: int) -> bool:
    """Compara en tiempo constante la contraseña con el hash guardado."""
    return hmac.compare_digest(_derive(password, salt, iterations), expected)


def burn_password_time(password: str) -> None:
    """Hace un cálculo PBKDF2 equivalente y lo descarta.

    Se usa cuando el usuario no existe, para que el tiempo de respuesta no
    revele si un nombre de usuario está registrado.
    """
    _derive(password, b"\x00" * SALT_BYTES, DEFAULT_ITERATIONS)


def generate_token() -> str:
    """Token de sesión aleatorio (URL-safe, 256 bits de entropía)."""
    return secrets.token_urlsafe(TOKEN_BYTES)


def hash_token(token: str) -> str:
    """SHA-256 en hexadecimal del token: es lo único que se guarda en la BD."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
