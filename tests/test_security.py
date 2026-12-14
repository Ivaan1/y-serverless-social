import hashlib

import pytest
from common import security


def test_hash_password_usa_sal_aleatoria_de_16_bytes():
    a = security.hash_password("contraseña-larga", iterations=1000)
    b = security.hash_password("contraseña-larga", iterations=1000)
    assert len(a.salt) == 16
    assert a.salt != b.salt
    assert a.hash != b.hash
    assert len(a.hash) == 32


def test_hash_password_es_pbkdf2_hmac_sha256():
    salt = bytes(range(16))
    result = security.hash_password("secreto", salt=salt, iterations=1000)
    assert result.hash == hashlib.pbkdf2_hmac("sha256", b"secreto", salt, 1000)
    assert result.iterations == 1000


def test_iteraciones_por_defecto_segun_owasp():
    assert security.DEFAULT_ITERATIONS >= 600_000


def test_hash_password_rechaza_iteraciones_no_positivas():
    with pytest.raises(ValueError):
        security.hash_password("x", iterations=0)


def test_verify_password_acepta_la_correcta_y_rechaza_otra():
    stored = security.hash_password("correcta", iterations=1000)
    assert security.verify_password("correcta", stored.hash, stored.salt, 1000)
    assert not security.verify_password("incorrecta", stored.hash, stored.salt, 1000)
    assert not security.verify_password("correcta", stored.hash, stored.salt, 999)


def test_verify_password_normaliza_unicode():
    # "ñ" precompuesta (NFC) frente a "n" + tilde combinante (NFD).
    stored = security.hash_password("piña", iterations=1000)
    assert security.verify_password("piña", stored.hash, stored.salt, 1000)


def test_verify_password_usa_compare_digest(monkeypatch):
    calls = []
    real = security.hmac.compare_digest

    def spy(a, b):
        calls.append((a, b))
        return real(a, b)

    monkeypatch.setattr(security.hmac, "compare_digest", spy)
    stored = security.hash_password("x", iterations=10)
    security.verify_password("x", stored.hash, stored.salt, 10)
    assert len(calls) == 1


def test_generate_token_es_aleatorio_y_url_safe():
    tokens = {security.generate_token() for _ in range(50)}
    assert len(tokens) == 50
    for token in tokens:
        assert len(token) == 43
        assert set(token) <= set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_")


def test_hash_token_es_sha256_hex():
    assert security.hash_token("abc") == hashlib.sha256(b"abc").hexdigest()
    assert len(security.hash_token(security.generate_token())) == 64
