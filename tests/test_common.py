"""common.config, common.db, common.responses y common.auth."""

import json
import logging
from datetime import datetime, timedelta
from unittest.mock import MagicMock

import pymysql
import pytest
from common import auth, config, db, security
from common.errors import AccountLocked, BadRequest, InvalidCredentials, Unauthorized
from common.responses import endpoint, error_response, ok
from conftest import NOW, VALID_TOKEN, auth_headers, make_event

# --- config -------------------------------------------------------------------


def test_require_env_elimina_espacios(monkeypatch):
    # Caso real: un espacio final en BUCKET_NAME provocó ParamValidationError en boto3.
    monkeypatch.setenv("BUCKET_NAME", "  p3-s3-prueba \n")
    assert config.bucket_name() == "p3-s3-prueba"


@pytest.mark.parametrize("value", [None, "", "   "])
def test_require_env_falta(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("BUCKET_NAME", raising=False)
    else:
        monkeypatch.setenv("BUCKET_NAME", value)
    with pytest.raises(config.ConfigError, match="BUCKET_NAME"):
        config.bucket_name()


def test_optional_env(monkeypatch):
    monkeypatch.setenv("DB_PORT", " 3307 ")
    assert config.optional_env("DB_PORT", "3306") == "3307"
    monkeypatch.setenv("DB_PORT", " ")
    assert config.optional_env("DB_PORT", "3306") == "3306"


# --- db -------------------------------------------------------------------------

ENV = {"DB_HOST": "rds.example ", "DB_USER": "p3_app", "DB_PASSWORD": "pw", "DB_NAME": "p3social"}


@pytest.fixture
def clean_db(monkeypatch):
    monkeypatch.setattr(db, "_connection", None)
    for name in ("DB_HOST", "DB_USER", "DB_PASSWORD", "DB_NAME", "DB_PORT", "DB_SSL_CA"):
        monkeypatch.delenv(name, raising=False)


def test_conexion_con_tls_y_reutilizada(monkeypatch, clean_db):
    for key, value in ENV.items():
        monkeypatch.setenv(key, value)
    fake = MagicMock()
    connect = MagicMock(return_value=fake)
    monkeypatch.setattr(pymysql, "connect", connect)

    assert db.get_connection() is fake
    assert db.get_connection() is fake

    connect.assert_called_once()
    kwargs = connect.call_args.kwargs
    assert kwargs["ssl"] == {"ca": "/opt/python/global-bundle.pem"}
    assert kwargs["host"] == "rds.example"
    assert kwargs["port"] == 3306
    assert kwargs["charset"] == "utf8mb4"
    assert "+00:00" in kwargs["init_command"]
    fake.ping.assert_called_once_with(reconnect=True)


def test_falta_variable_de_entorno_de_bd(clean_db):
    with pytest.raises(config.ConfigError, match="DB_HOST"):
        db.get_connection()


def test_transaction_commit_y_rollback():
    conn = MagicMock()
    with db.transaction(conn):
        pass
    conn.commit.assert_called_once()

    conn = MagicMock()
    with pytest.raises(ValueError), db.transaction(conn):
        raise ValueError
    conn.rollback.assert_called_once()
    conn.commit.assert_not_called()


def test_utcnow_naive_y_en_milisegundos():
    now = db.utcnow()
    assert now.tzinfo is None
    assert now.microsecond % 1000 == 0


# --- responses ------------------------------------------------------------------


def test_ok_serializa_fechas_y_unicode():
    response = ok({"fecha": datetime(2026, 1, 2, 3, 4, 5, 123000), "texto": "ñ"}, status=201)
    assert response["statusCode"] == 201
    assert response["headers"]["Content-Type"].startswith("application/json")
    assert response["headers"]["Cache-Control"] == "no-store"
    assert json.loads(response["body"]) == {"fecha": "2026-01-02T03:04:05.123Z", "texto": "ñ"}
    assert "ñ" in response["body"]


def test_error_response_incluye_codigo_detalles_y_cabeceras():
    err = AccountLocked(details={"bloqueado_hasta": "x"}, headers={"Retry-After": "60"})
    response = error_response(err)
    assert response["statusCode"] == 423
    assert response["headers"]["Retry-After"] == "60"
    assert json.loads(response["body"])["error"] == {
        "codigo": "cuenta_bloqueada",
        "mensaje": AccountLocked.message,
        "bloqueado_hasta": "x",
    }


def test_credenciales_invalidas_es_401_con_mensaje_generico():
    response = error_response(InvalidCredentials())
    assert response["statusCode"] == 401
    assert json.loads(response["body"])["error"]["mensaje"] == "Usuario o contraseña incorrectos."


def test_endpoint_devuelve_la_respuesta_del_handler():
    @endpoint("GET")
    def handler(event, context):
        return ok({"hola": "mundo"})

    assert handler(make_event("GET"), None)["statusCode"] == 200


def test_endpoint_rechaza_otro_metodo():
    @endpoint("POST")
    def handler(event, context):
        raise AssertionError("no debería ejecutarse")

    response = handler(make_event("GET"), None)
    assert response["statusCode"] == 405
    assert response["headers"]["Allow"] == "POST"


def test_endpoint_convierte_api_error():
    @endpoint("POST")
    def handler(event, context):
        raise BadRequest("Mal.", code="mal")

    response = handler(make_event("POST"), None)
    assert response["statusCode"] == 400
    assert json.loads(response["body"])["error"]["codigo"] == "mal"


def test_endpoint_oculta_errores_internos(caplog):
    @endpoint("GET")
    def handler(event, context):
        raise RuntimeError("detalle interno con DB_PASSWORD")

    with caplog.at_level(logging.ERROR):
        response = handler(make_event("GET"), None)
    assert response["statusCode"] == 500
    assert "DB_PASSWORD" not in response["body"]
    assert "Error no controlado" in caplog.text


# --- auth.validate_session ------------------------------------------------------


def session_row(**overrides):
    row = {
        "usuario_id": 7,
        "username": "alice",
        "expira_en": NOW + timedelta(minutes=30),
        "revocado_en": None,
    }
    return {**row, **overrides}


def test_sesion_valida_devuelve_usuario(conn):
    conn.cursor_mock.fetchone.return_value = session_row()
    user = auth.validate_session(conn, make_event(headers=auth_headers()), now=NOW)
    assert user == auth.User(7, "alice")
    # Se busca por el hash del token, pasado como parámetro.
    sql, params = conn.cursor_mock.execute.call_args.args
    assert params == (security.hash_token(VALID_TOKEN),)
    assert VALID_TOKEN not in sql


@pytest.mark.parametrize(
    "row",
    [
        None,
        session_row(expira_en=NOW),
        session_row(expira_en=NOW - timedelta(seconds=1)),
        session_row(revocado_en=NOW - timedelta(minutes=1)),
    ],
)
def test_sesion_inexistente_caducada_o_revocada(conn, row):
    conn.cursor_mock.fetchone.return_value = row
    with pytest.raises(Unauthorized):
        auth.validate_session(conn, make_event(headers=auth_headers()), now=NOW)


def test_sesion_sin_token_no_consulta_la_bd(conn):
    with pytest.raises(Unauthorized):
        auth.validate_session(conn, make_event(), now=NOW)
    conn.cursor.assert_not_called()
