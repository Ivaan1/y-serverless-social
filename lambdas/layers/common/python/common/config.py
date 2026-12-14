"""Configuración desde variables de entorno y clientes de AWS compartidos."""

from __future__ import annotations

import os
from typing import Any


class ConfigError(RuntimeError):
    """Falta una variable de entorno obligatoria."""


def require_env(name: str) -> str:
    """Valor de ``name`` sin espacios en los extremos, o ``ConfigError`` si falta.

    El ``strip()`` evita errores difíciles de ver, como un espacio final en
    ``BUCKET_NAME`` (provocó un ParamValidationError en boto3). El mensaje de error nunca
    incluye el valor.
    """
    value = os.environ.get(name, "").strip()
    if not value:
        raise ConfigError(f"Falta la variable de entorno obligatoria {name}")
    return value


def optional_env(name: str, default: str) -> str:
    """Valor de ``name`` sin espacios en los extremos, o ``default`` si falta."""
    return os.environ.get(name, "").strip() or default


def bucket_name() -> str:
    """Bucket privado de multimedia (``BUCKET_NAME``)."""
    return require_env("BUCKET_NAME")


_s3_client: Any = None


def s3_client() -> Any:
    """Cliente de S3 reutilizado entre invocaciones (SigV4, estilo virtual-host).

    Las Lambdas llegan a S3 por el Gateway Endpoint de la VPC.
    """
    global _s3_client
    if _s3_client is None:
        import boto3
        from botocore.config import Config

        _s3_client = boto3.client(
            "s3", config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"})
        )
    return _s3_client
