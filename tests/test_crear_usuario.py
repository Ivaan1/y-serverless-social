import crear_usuario
import pytest
from common import security


def test_build_user_sql_contiene_hash_y_sal_en_hexadecimal():
    stored = security.hash_password("contraseña-segura", iterations=1000)
    sql = crear_usuario.build_user_sql("alice", stored)
    assert "'alice'" in sql
    assert f"UNHEX('{stored.hash.hex()}')" in sql
    assert f"UNHEX('{stored.salt.hex()}')" in sql
    assert "1000) AS nuevo" in sql
    assert "ON DUPLICATE KEY UPDATE" in sql
    assert "contraseña-segura" not in sql


def test_build_user_sql_rechaza_nombres_peligrosos():
    stored = security.hash_password("x", iterations=1)
    with pytest.raises(ValueError):
        crear_usuario.build_user_sql("alice'); DROP TABLE usuarios; --", stored)


@pytest.mark.parametrize(
    ("password", "ok"),
    [("corta", False), ("x" * 12, True), ("x" * 128, True), ("x" * 129, False)],
)
def test_check_password(password, ok):
    assert (crear_usuario.check_password(password) is None) is ok


def test_main_escribe_el_fichero_sin_la_contrasena(tmp_path, monkeypatch):
    monkeypatch.setattr(crear_usuario.getpass, "getpass", lambda prompt: "una-contraseña-larga")
    salida = tmp_path / "seed.sql"
    assert crear_usuario.main(["alice", "bob", "--iteraciones", "10", "--salida", str(salida)]) == 0
    sql = salida.read_text(encoding="utf-8")
    assert sql.count("INSERT INTO usuarios") == 2
    assert "una-contraseña-larga" not in sql


def test_main_rechaza_usuarios_invalidos():
    with pytest.raises(SystemExit):
        crear_usuario.main(["a b"])
