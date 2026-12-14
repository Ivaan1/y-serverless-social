"""Utilidades comunes de los tests (sin base de datos ni AWS reales)."""

from __future__ import annotations

import base64
import importlib.util
import json
import sys
from datetime import datetime
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest.mock import MagicMock

import pytest

NOW = datetime(2026, 12, 14, 12, 0, 0)
VALID_TOKEN = "A" * 43  # Mismo formato que secrets.token_urlsafe(32)
LAMBDAS_DIR = Path(__file__).resolve().parent.parent / "lambdas"


def load_lambda(name: str) -> ModuleType:
    """Importa ``lambdas/<name>/lambda_function.py`` con un nombre de módulo único.

    Todas las funciones se llaman ``lambda_function``; sin esto chocarían en ``sys.modules``.
    """
    module_name = "lambda_" + name.replace("-", "_")
    if module_name in sys.modules:
        return sys.modules[module_name]
    spec = importlib.util.spec_from_file_location(
        module_name, LAMBDAS_DIR / name / "lambda_function.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def make_event(
    method: str = "GET",
    *,
    headers: dict[str, str] | None = None,
    body: Any = None,
    base64_body: bool = False,
    query: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Evento de URL de función (payload 2.0) mínimo."""
    raw = body if isinstance(body, str) or body is None else json.dumps(body)
    if raw is not None and base64_body:
        raw = base64.b64encode(raw.encode()).decode()
    return {
        "version": "2.0",
        "headers": headers or {},
        "queryStringParameters": query,
        "requestContext": {"http": {"method": method}},
        "body": raw,
        "isBase64Encoded": base64_body,
    }


def auth_headers(token: str = VALID_TOKEN) -> dict[str, str]:
    return {"authorization": f"Bearer {token}"}


@pytest.fixture
def conn() -> MagicMock:
    """Conexión PyMySQL simulada; ``conn.cursor()`` funciona como context manager."""
    connection = MagicMock(name="conn")
    cursor = MagicMock(name="cursor")
    connection.cursor.return_value.__enter__.return_value = cursor
    connection.cursor_mock = cursor
    return connection


@pytest.fixture
def s3() -> MagicMock:
    client = MagicMock(name="s3")
    client.generate_presigned_url.side_effect = lambda op, Params, ExpiresIn: (
        f"https://firmada.example/{Params['Key']}"
    )
    return client
