"""p3-social-get-posts: listado privado, paginación por cursor y URLs de lectura."""

import json
from datetime import datetime, timedelta
from unittest.mock import MagicMock

import pytest
from common.auth import User
from common.errors import BadRequest
from conftest import NOW, auth_headers, load_lambda, make_event

get_posts = load_lambda("p3-social-get-posts")
ALICE = User(7, "alice")
KEY = "users/7/" + "b" * 32 + ".jpg"


def row(post_id, minutes_ago=0, media_key=None, media_tipo=None):
    return {
        "id": post_id,
        "texto": f"post {post_id}",
        "media_key": media_key,
        "media_tipo": media_tipo,
        "creado_en": NOW - timedelta(minutes=minutes_ago),
    }


# --- cursor -------------------------------------------------------------------


def test_cursor_ida_y_vuelta():
    fecha = datetime(2026, 12, 14, 10, 30, 0, 123000)
    cursor = get_posts.encode_cursor(fecha, 42)
    assert "=" not in cursor
    assert get_posts.decode_cursor(cursor) == (fecha, 42)


@pytest.mark.parametrize(
    "cursor",
    ["no-es-base64!", "aGVsbG8", get_posts.encode_cursor(NOW, 1)[:-3] + "AAA", "x" * 300],
)
def test_cursor_invalido(cursor):
    with pytest.raises(BadRequest) as exc:
        get_posts.decode_cursor(cursor)
    assert exc.value.code == "cursor_invalido"


# --- SQL ------------------------------------------------------------------------


def test_fetch_posts_con_y_sin_cursor():
    cur = MagicMock()
    cur.fetchall.return_value = []
    get_posts.fetch_posts(cur, 7, 21, None)
    assert cur.execute.call_args.args[1] == (7, 21)

    fecha = datetime(2026, 1, 1)
    get_posts.fetch_posts(cur, 7, 21, (fecha, 5))
    assert cur.execute.call_args.args[1] == (7, fecha, fecha, 5, 21)


def test_presigned_read_url(s3):
    assert get_posts.presigned_read_url(s3, "b", KEY) == f"https://firmada.example/{KEY}"
    s3.generate_presigned_url.assert_called_once_with(
        "get_object", Params={"Bucket": "b", "Key": KEY}, ExpiresIn=300
    )


# --- list_posts -----------------------------------------------------------------


def test_primera_pagina_sin_mas_resultados(conn, s3, monkeypatch):
    calls = []
    rows = [row(2, 0, KEY, "image/jpeg"), row(1, 5)]
    monkeypatch.setattr(
        get_posts,
        "fetch_posts",
        lambda cur, uid, limit, before: calls.append((uid, limit, before)) or rows,
    )
    result = get_posts.list_posts(conn, s3, "b", ALICE)

    assert calls == [(7, get_posts.PAGE_SIZE + 1, None)]
    assert [p["id"] for p in result["publicaciones"]] == [2, 1]
    assert result["publicaciones"][0]["media_url"] == f"https://firmada.example/{KEY}"
    assert result["publicaciones"][1]["media_url"] is None
    assert "media_key" not in result["publicaciones"][0]
    assert result["siguiente_cursor"] is None


def test_paginado_devuelve_cursor_del_ultimo(conn, s3, monkeypatch):
    rows = [row(100 - i, i) for i in range(get_posts.PAGE_SIZE + 1)]
    monkeypatch.setattr(get_posts, "fetch_posts", lambda cur, uid, limit, before: rows)
    result = get_posts.list_posts(conn, s3, "b", ALICE)

    assert len(result["publicaciones"]) == get_posts.PAGE_SIZE
    last = rows[get_posts.PAGE_SIZE - 1]
    assert get_posts.decode_cursor(result["siguiente_cursor"]) == (last["creado_en"], last["id"])


def test_con_cursor_pasa_la_posicion(conn, s3, monkeypatch):
    calls = []
    monkeypatch.setattr(
        get_posts, "fetch_posts", lambda cur, uid, limit, before: calls.append(before) or []
    )
    result = get_posts.list_posts(conn, s3, "b", ALICE, get_posts.encode_cursor(NOW, 5))
    assert calls == [(NOW, 5)]
    assert result == {"publicaciones": [], "siguiente_cursor": None}


def test_handler_lista_solo_las_del_usuario_del_token(conn, s3, monkeypatch):
    seen = []
    monkeypatch.setattr(get_posts, "get_connection", lambda: conn)
    monkeypatch.setattr(get_posts, "validate_session", lambda c, e: ALICE)
    monkeypatch.setattr(get_posts, "s3_client", lambda: s3)
    monkeypatch.setattr(get_posts, "bucket_name", lambda: "b")
    monkeypatch.setattr(
        get_posts, "fetch_posts", lambda cur, uid, limit, before: seen.append(uid) or [row(1)]
    )
    event = make_event("GET", headers=auth_headers(), query={"usuario_id": "1"})
    response = get_posts.lambda_handler(event, None)
    assert response["statusCode"] == 200
    assert seen == [7]
    assert json.loads(response["body"])["publicaciones"][0]["id"] == 1
