"""p3-social-search-users: validación de la búsqueda, escapado de LIKE y resultados."""

import json

import pytest
from common.auth import User
from common.errors import BadRequest
from conftest import auth_headers, load_lambda, make_event

search = load_lambda("p3-social-search-users")
ALICE = User(7, "alice")


@pytest.mark.parametrize(
    ("value", "expected"),
    [("bo", "bo"), ("  bob ", "bob"), ("@bob", "bob"), ("a" * 30, "a" * 30)],
)
def test_query_valida(value, expected):
    assert search.validate_query(value) == expected


@pytest.mark.parametrize("value", [None, "", "   ", "@", "a" * 31])
def test_query_invalida(value):
    with pytest.raises(BadRequest) as exc:
        search.validate_query(value)
    assert exc.value.code == "busqueda_invalida"


@pytest.mark.parametrize(
    ("text", "pattern"),
    [
        ("bob", "bob%"),
        ("b_b", "b!_b%"),
        ("100%", "100!%%"),
        ("a!b", "a!!b%"),
    ],
)
def test_like_prefix_escapa_comodines(text, pattern):
    assert search.like_prefix(text) == pattern


def test_search_users_parametrizado_y_excluye_al_propio(conn):
    conn.cursor_mock.fetchall.return_value = [
        {"username": "bob", "siguiendo": 1},
        {"username": "bobby", "siguiendo": 0},
    ]
    result = search.search_users(conn, ALICE, "b_")

    sql, params = conn.cursor_mock.execute.call_args.args
    assert params == (7, "b!_%", 7, search.MAX_RESULTS)
    assert "b_" not in sql
    assert "u.id <> %s" in sql
    assert result == [
        {"username": "bob", "siguiendo": True},
        {"username": "bobby", "siguiendo": False},
    ]


def test_handler(conn, monkeypatch):
    conn.cursor_mock.fetchall.return_value = [{"username": "bob", "siguiendo": 0}]
    monkeypatch.setattr(search, "get_connection", lambda: conn)
    monkeypatch.setattr(search, "validate_session", lambda c, e: ALICE)
    response = search.lambda_handler(
        make_event("GET", headers=auth_headers(), query={"q": "bo"}), None
    )
    assert response["statusCode"] == 200
    assert json.loads(response["body"]) == {"usuarios": [{"username": "bob", "siguiendo": False}]}


def test_handler_sin_query_400(conn, monkeypatch):
    monkeypatch.setattr(search, "get_connection", lambda: conn)
    monkeypatch.setattr(search, "validate_session", lambda c, e: ALICE)
    response = search.lambda_handler(make_event("GET", headers=auth_headers()), None)
    assert response["statusCode"] == 400


def test_handler_sin_token_401(conn, monkeypatch):
    monkeypatch.setattr(search, "get_connection", lambda: conn)
    response = search.lambda_handler(make_event("GET", query={"q": "bo"}), None)
    assert response["statusCode"] == 401
