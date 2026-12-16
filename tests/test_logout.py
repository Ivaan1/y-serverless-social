"""p3-social-logout: revocación de la sesión en el servidor."""

import json

from common.auth import User
from common.errors import Unauthorized
from common.security import hash_token
from conftest import NOW, VALID_TOKEN, auth_headers, load_lambda, make_event

logout = load_lambda("p3-social-logout")
ALICE = User(7, "alice")


def test_revoca_por_hash_y_usuario(conn):
    logout.revoke_session(conn, ALICE, VALID_TOKEN, now=NOW)
    sql, params = conn.cursor_mock.execute.call_args.args
    assert sql.strip().startswith("UPDATE sesiones")
    assert "revocado_en IS NULL" in sql
    # En la BD solo se busca por el hash; el token en claro nunca llega a la consulta.
    assert params == (NOW, hash_token(VALID_TOKEN), 7)
    assert VALID_TOKEN not in params


# --- handler --------------------------------------------------------------------


def test_handler_revoca_y_responde_200(conn, monkeypatch):
    monkeypatch.setattr(logout, "get_connection", lambda: conn)
    monkeypatch.setattr(logout, "validate_session", lambda c, e: ALICE)
    response = logout.lambda_handler(make_event("POST", headers=auth_headers()), None)
    assert response["statusCode"] == 200
    assert json.loads(response["body"]) == {"revocada": True}
    _, params = conn.cursor_mock.execute.call_args.args
    assert params[1:] == (hash_token(VALID_TOKEN), 7)


def test_handler_sin_token_401_sin_tocar_la_bd(conn, monkeypatch):
    monkeypatch.setattr(logout, "get_connection", lambda: conn)
    response = logout.lambda_handler(make_event("POST"), None)
    assert response["statusCode"] == 401
    conn.cursor_mock.execute.assert_not_called()


def test_handler_token_ya_revocado_401(conn, monkeypatch):
    def rechazar(c, e):
        raise Unauthorized()

    monkeypatch.setattr(logout, "get_connection", lambda: conn)
    monkeypatch.setattr(logout, "validate_session", rechazar)
    response = logout.lambda_handler(make_event("POST", headers=auth_headers()), None)
    assert response["statusCode"] == 401
    conn.cursor_mock.execute.assert_not_called()


def test_handler_metodo_no_permitido(conn, monkeypatch):
    monkeypatch.setattr(logout, "get_connection", lambda: conn)
    response = logout.lambda_handler(make_event("GET", headers=auth_headers()), None)
    assert response["statusCode"] == 405
    assert response["headers"]["Allow"] == "POST"
