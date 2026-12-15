"""p3-social-get-feed: timeline de seguidos, autor, cursor y URLs de lectura."""

import json
from datetime import datetime, timedelta
from unittest.mock import MagicMock

import pytest
from common.auth import User
from common.errors import BadRequest
from conftest import NOW, auth_headers, load_lambda, make_event

feed = load_lambda("p3-social-get-feed")
ALICE = User(7, "alice")
KEY = "users/8/" + "c" * 32 + ".mp4"


def row(post_id, autor="alice", minutes_ago=0, media_key=None, media_tipo=None):
    return {
        "id": post_id,
        "autor": autor,
        "texto": f"post {post_id}",
        "media_key": media_key,
        "media_tipo": media_tipo,
        "creado_en": NOW - timedelta(minutes=minutes_ago),
    }


def test_cursor_ida_y_vuelta():
    fecha = datetime(2026, 12, 14, 10, 30, 0, 123000)
    assert feed.decode_cursor(feed.encode_cursor(fecha, 42)) == (fecha, 42)


@pytest.mark.parametrize("cursor", ["no-es-base64!", "aGVsbG8", "x" * 300])
def test_cursor_invalido(cursor):
    with pytest.raises(BadRequest):
        feed.decode_cursor(cursor)


def test_fetch_feed_solo_seguidos():
    cur = MagicMock()
    cur.fetchall.return_value = []
    feed.fetch_feed(cur, 7, 21, None)
    sql, params = cur.execute.call_args.args
    assert "JOIN seguidores" in sql
    assert "p.usuario_id = %s" not in sql  # Las propias no entran en el timeline
    assert params == (7, 21)

    feed.fetch_feed(cur, 7, 21, (NOW, 5))
    assert cur.execute.call_args.args[1] == (7, NOW, NOW, 5, 21)


def test_list_feed_incluye_autor_y_url_firmada(conn, s3, monkeypatch):
    rows = [row(3, "bob", 0, KEY, "video/mp4"), row(2, "carol", 1)]
    monkeypatch.setattr(feed, "fetch_feed", lambda cur, uid, limit, before: rows)
    result = feed.list_feed(conn, s3, "b", ALICE)

    first, second = result["publicaciones"]
    assert first["autor"] == {"username": "bob"}
    assert first["media_url"] == f"https://firmada.example/{KEY}"
    assert "media_key" not in first
    assert second["autor"] == {"username": "carol"}
    assert second["media_url"] is None
    assert result["siguiente_cursor"] is None


def test_list_feed_paginado(conn, s3, monkeypatch):
    rows = [row(100 - i, minutes_ago=i) for i in range(feed.PAGE_SIZE + 1)]
    monkeypatch.setattr(feed, "fetch_feed", lambda cur, uid, limit, before: rows)
    result = feed.list_feed(conn, s3, "b", ALICE)
    assert len(result["publicaciones"]) == feed.PAGE_SIZE
    last = rows[feed.PAGE_SIZE - 1]
    assert feed.decode_cursor(result["siguiente_cursor"]) == (last["creado_en"], last["id"])


def test_handler_usa_el_usuario_del_token(conn, s3, monkeypatch):
    seen = []
    monkeypatch.setattr(feed, "get_connection", lambda: conn)
    monkeypatch.setattr(feed, "validate_session", lambda c, e: ALICE)
    monkeypatch.setattr(feed, "s3_client", lambda: s3)
    monkeypatch.setattr(feed, "bucket_name", lambda: "b")
    monkeypatch.setattr(
        feed, "fetch_feed", lambda cur, uid, limit, before: seen.append(uid) or [row(1, "bob")]
    )
    event = make_event("GET", headers=auth_headers(), query={"usuario_id": "1"})
    response = feed.lambda_handler(event, None)
    assert response["statusCode"] == 200
    assert seen == [7]
    assert json.loads(response["body"])["publicaciones"][0]["autor"] == {"username": "bob"}
