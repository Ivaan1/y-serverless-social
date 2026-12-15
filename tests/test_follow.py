"""p3-social-follow: seguir / dejar de seguir, idempotencia y despacho por método."""

import json

import pytest
from common.auth import User
from common.errors import BadRequest
from conftest import auth_headers, load_lambda, make_event

follow = load_lambda("p3-social-follow")
ALICE = User(7, "alice")
BOB = {"id": 8, "username": "bob"}


@pytest.mark.parametrize("body", [{}, {"username": "x"}, {"username": 8}, {"username": "a b"}])
def test_target_invalido(body):
    with pytest.raises(BadRequest) as exc:
        follow.validate_target(body)
    assert exc.value.code == "usuario_invalido"


def test_usuario_inexistente_404(conn):
    conn.cursor_mock.fetchone.return_value = None
    with pytest.raises(follow.UserNotFound) as exc:
        follow.follow(conn, ALICE, "nadie")
    assert exc.value.status == 404


@pytest.mark.parametrize("action", [follow.follow, follow.unfollow])
def test_no_puede_seguirse_a_si_mismo(conn, action):
    conn.cursor_mock.fetchone.return_value = {"id": 7, "username": "alice"}
    with pytest.raises(BadRequest) as exc:
        action(conn, ALICE, "alice")
    assert exc.value.code == "seguimiento_propio"


def test_follow_es_idempotente(conn):
    conn.cursor_mock.fetchone.return_value = BOB
    assert follow.follow(conn, ALICE, "Bob") == {"username": "bob", "siguiendo": True}
    sql, params = conn.cursor_mock.execute.call_args.args
    assert "ON DUPLICATE KEY UPDATE" in sql
    assert params == (7, 8)  # El seguidor sale del token, nunca del cuerpo


def test_unfollow(conn):
    conn.cursor_mock.fetchone.return_value = BOB
    assert follow.unfollow(conn, ALICE, "bob") == {"username": "bob", "siguiendo": False}
    sql, params = conn.cursor_mock.execute.call_args.args
    assert sql.startswith("DELETE")
    assert params == (7, 8)


# --- handler --------------------------------------------------------------------


@pytest.fixture
def handler_env(conn, monkeypatch):
    conn.cursor_mock.fetchone.return_value = BOB
    monkeypatch.setattr(follow, "get_connection", lambda: conn)
    monkeypatch.setattr(follow, "validate_session", lambda c, e: ALICE)
    return conn


@pytest.mark.parametrize(("method", "siguiendo"), [("POST", True), ("DELETE", False)])
def test_handler_despacha_por_metodo(handler_env, method, siguiendo):
    event = make_event(method, headers=auth_headers(), body={"username": "bob"})
    response = follow.lambda_handler(event, None)
    assert response["statusCode"] == 200
    assert json.loads(response["body"]) == {"username": "bob", "siguiendo": siguiendo}


def test_handler_metodo_no_permitido(handler_env):
    response = follow.lambda_handler(make_event("GET", headers=auth_headers()), None)
    assert response["statusCode"] == 405
    assert response["headers"]["Allow"] == "POST, DELETE"


def test_handler_sin_token_401(conn, monkeypatch):
    monkeypatch.setattr(follow, "get_connection", lambda: conn)
    response = follow.lambda_handler(make_event("POST", body={"username": "bob"}), None)
    assert response["statusCode"] == 401
