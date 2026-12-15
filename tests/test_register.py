"""p3-social-register: validación, hash de la contraseña y usuario duplicado."""

import json

import pytest
from common import security
from common.errors import BadRequest
from conftest import load_lambda, make_event
from pymysql.err import IntegrityError, OperationalError

register = load_lambda("p3-social-register")


@pytest.fixture
def fast_hash(monkeypatch):
    """PBKDF2 con pocas iteraciones para que los tests sean rápidos."""
    original = security.hash_password
    monkeypatch.setattr(security, "hash_password", lambda pw: original(pw, iterations=1000))


# --- validación -----------------------------------------------------------------


def test_registro_valido():
    body = {"username": "nuevo_1", "password": "12345678"}
    assert register.validate_registration(body) == ("nuevo_1", "12345678")


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ({}, "usuario_invalido"),
        ({"username": "ab", "password": "12345678"}, "usuario_invalido"),
        ({"username": "a" * 31, "password": "12345678"}, "usuario_invalido"),
        ({"username": "con espacio", "password": "12345678"}, "usuario_invalido"),
        ({"username": "ñandú", "password": "12345678"}, "usuario_invalido"),
        ({"username": 123, "password": "12345678"}, "usuario_invalido"),
        ({"username": "nuevo", "password": "1234567"}, "contrasena_invalida"),
        ({"username": "nuevo", "password": "x" * 129}, "contrasena_invalida"),
        ({"username": "nuevo", "password": None}, "contrasena_invalida"),
    ],
)
def test_registro_invalido(body, code):
    with pytest.raises(BadRequest) as exc:
        register.validate_registration(body)
    assert exc.value.code == code


# --- register -------------------------------------------------------------------


def test_guarda_hash_pbkdf2_y_no_la_contrasena(conn, fast_hash):
    conn.cursor_mock.lastrowid = 9
    user = register.register(conn, "nuevo", "contraseña-segura")

    assert user.to_dict() == {"id": 9, "username": "nuevo"}
    sql, (username, pw_hash, salt, iteraciones) = conn.cursor_mock.execute.call_args.args
    assert "contraseña-segura" not in sql
    assert username == "nuevo"
    assert len(salt) == security.SALT_BYTES
    assert security.verify_password("contraseña-segura", pw_hash, salt, iteraciones)


def test_usuario_duplicado_devuelve_409(conn, fast_hash):
    conn.cursor_mock.execute.side_effect = IntegrityError(1062, "Duplicate entry")
    with pytest.raises(register.UsernameTaken) as exc:
        register.register(conn, "alice", "12345678")
    assert exc.value.status == 409


def test_otros_errores_de_bd_no_se_ocultan(conn, fast_hash):
    conn.cursor_mock.execute.side_effect = OperationalError(2013, "Lost connection")
    with pytest.raises(OperationalError):
        register.register(conn, "alice", "12345678")


# --- handler --------------------------------------------------------------------


def test_handler_responde_201(conn, fast_hash, monkeypatch):
    conn.cursor_mock.lastrowid = 9
    monkeypatch.setattr(register, "get_connection", lambda: conn)
    event = make_event("POST", body={"username": "nuevo", "password": "12345678"})
    response = register.lambda_handler(event, None)
    assert response["statusCode"] == 201
    assert json.loads(response["body"]) == {"usuario": {"id": 9, "username": "nuevo"}}


@pytest.mark.parametrize(
    ("event", "status"),
    [
        (make_event("GET"), 405),
        (make_event("POST", body={"username": "x", "password": "12345678"}), 400),
    ],
)
def test_handler_errores(conn, monkeypatch, event, status):
    monkeypatch.setattr(register, "get_connection", lambda: conn)
    assert register.lambda_handler(event, None)["statusCode"] == status
