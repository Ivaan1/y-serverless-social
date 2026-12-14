"""common.validation: reglas de adjuntos compartidas por upload-url y create-post."""

import re

import pytest
from common.errors import BadRequest
from common.validation import MEDIA_RULES, MIB, build_media_key, parse_media_key

PNG = MEDIA_RULES["image/png"]
KEY = "users/7/" + "a" * 32 + ".png"


def test_limites_de_tamano_del_enunciado():
    assert MEDIA_RULES["image/jpeg"].max_bytes == 10 * MIB
    assert MEDIA_RULES["image/png"].max_bytes == 10 * MIB
    assert MEDIA_RULES["image/webp"].max_bytes == 10 * MIB
    assert MEDIA_RULES["video/mp4"].max_bytes == 50 * MIB
    assert set(MEDIA_RULES) == {"image/jpeg", "image/png", "image/webp", "video/mp4"}


def test_build_media_key_con_prefijo_del_usuario():
    key = build_media_key(7, PNG)
    assert re.fullmatch(r"users/7/[0-9a-f]{32}\.png", key)
    assert build_media_key(7, PNG) != key


def test_parse_media_key_devuelve_la_regla():
    assert parse_media_key(KEY, 7) is PNG


def test_parse_media_key_acepta_lo_que_genera_build():
    for rule in MEDIA_RULES.values():
        assert parse_media_key(build_media_key(3, rule), 3) is rule


def test_parse_media_key_ajena():
    with pytest.raises(BadRequest) as exc:
        parse_media_key(KEY, 8)
    assert exc.value.code == "adjunto_ajeno"


@pytest.mark.parametrize(
    "key",
    [
        None,
        123,
        "",
        "users/7/../8/" + "a" * 32 + ".png",
        "users/7/" + "a" * 32 + ".gif",
        "users/7/" + "a" * 31 + ".png",
        "otro/7/" + "a" * 32 + ".png",
        "/users/7/" + "a" * 32 + ".png",
        "users/07x/" + "a" * 32 + ".png",
        "users/7/" + "a" * 300 + ".png",
    ],
)
def test_parse_media_key_invalida(key):
    with pytest.raises(BadRequest) as exc:
        parse_media_key(key, 7)
    assert exc.value.code == "adjunto_invalido"
