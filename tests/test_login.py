"""p3-social-login: validación, bloqueo temporal y creación de la sesión."""

import json
from datetime import timedelta

import pytest
from common import security
from common.errors import AccountLocked, BadRequest, InvalidCredentials
from conftest import NOW, load_lambda, make_event

login = load_lambda("p3-social-login")
ITER = 1000  # Iteraciones bajas para que los tests sean rápidos


def make_user(password="correcta-123", intentos=0, bloqueado_hasta=None):
    stored = security.hash_password(password, iterations=ITER)
    return {
        "id": 7,
        "username": "alice",
        "password_hash": stored.hash,
        "salt": stored.salt,
        "iteraciones": ITER,
        "intentos_fallidos": intentos,
        "bloqueado_hasta": bloqueado_hasta,
    }


@pytest.fixture
def db(monkeypatch):
    """Sustituye el acceso a datos de la función y registra las llamadas."""
    state = {"user": None, "login_state": [], "sessions": []}
    monkeypatch.setattr(login, "get_user", lambda cur, username: state["user"])
    monkeypatch.setattr(
        login,
        "set_login_state",
        lambda cur, uid, intentos, hasta: state["login_state"].append((uid, intentos, hasta)),
    )
    monkeypatch.setattr(
        login,
        "insert_session",
        lambda cur, uid, th, creado, expira: state["sessions"].append((uid, th, creado, expira)),
    )
    monkeypatch.setattr(security, "burn_password_time", lambda pw: None)
    return state


# --- validación de la petición ----------------------------------------------


def test_credenciales_validas():
    assert login.validate_credentials({"username": "alice_1", "password": "x"}) == ("alice_1", "x")


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"username": "alice"},
        {"password": "x"},
        {"username": "al", "password": "x"},
        {"username": "a" * 31, "password": "x"},
        {"username": "alice; DROP", "password": "x"},
        {"username": "alice", "password": ""},
        {"username": "alice", "password": "x" * 129},
        {"username": 123, "password": "x"},
        {"username": "alice", "password": ["x"]},
    ],
)
def test_credenciales_invalidas(body):
    with pytest.raises(BadRequest):
        login.validate_credentials(body)


# --- reglas de bloqueo ----------------------------------------------------------


def test_is_locked():
    assert login.is_locked(NOW + timedelta(seconds=1), NOW)
    assert not login.is_locked(NOW, NOW)
    assert not login.is_locked(None, NOW)


def test_bloqueo_vencido_reinicia_intentos():
    assert login.effective_failed_attempts(3, NOW - timedelta(seconds=1), NOW) == 0
    assert login.effective_failed_attempts(2, None, NOW) == 2


def test_next_failure_state_bloquea_al_tercer_fallo():
    assert login.next_failure_state(0, NOW) == (1, None)
    assert login.next_failure_state(1, NOW) == (2, None)
    assert login.next_failure_state(2, NOW) == (3, NOW + timedelta(minutes=5))


# --- login ----------------------------------------------------------------------


def test_login_correcto_crea_sesion_de_una_hora(conn, db):
    db["user"] = make_user(intentos=2)
    result = login.login(conn, "alice", "correcta-123", now=NOW)

    assert result["usuario"] == {"id": 7, "username": "alice"}
    assert result["expira_en"] == NOW + timedelta(hours=1)
    assert db["login_state"] == [(7, 0, None)]
    [(uid, token_hash, creado, expira)] = db["sessions"]
    assert (uid, creado, expira) == (7, NOW, NOW + timedelta(hours=1))
    # En la BD solo se guarda el hash del token, nunca el token.
    assert token_hash == security.hash_token(result["token"])
    assert token_hash != result["token"]
    conn.commit.assert_called_once()


def test_usuario_inexistente_mismo_error_que_contrasena_incorrecta(conn, db, monkeypatch):
    burned = []
    monkeypatch.setattr(security, "burn_password_time", burned.append)

    with pytest.raises(InvalidCredentials) as inexistente:
        login.login(conn, "nadie", "x", now=NOW)
    assert burned == ["x"]  # Se gasta el mismo tiempo que con un usuario real

    db["user"] = make_user()
    with pytest.raises(InvalidCredentials) as incorrecta:
        login.login(conn, "alice", "mala", now=NOW)

    assert inexistente.value.message == incorrecta.value.message
    assert inexistente.value.status == incorrecta.value.status == 401


def test_login_fallido_suma_intento_y_hace_commit(conn, db):
    db["user"] = make_user(intentos=0)
    with pytest.raises(InvalidCredentials):
        login.login(conn, "alice", "mala", now=NOW)
    assert db["login_state"] == [(7, 1, None)]
    assert db["sessions"] == []
    # El contador debe persistir aunque la respuesta sea un error.
    conn.commit.assert_called_once()
    conn.rollback.assert_not_called()


def test_tercer_fallo_bloquea_cinco_minutos(conn, db):
    db["user"] = make_user(intentos=2)
    with pytest.raises(InvalidCredentials):
        login.login(conn, "alice", "mala", now=NOW)
    assert db["login_state"] == [(7, 3, NOW + timedelta(minutes=5))]


def test_cuenta_bloqueada_devuelve_423_aunque_la_contrasena_sea_correcta(conn, db):
    hasta = NOW + timedelta(minutes=3)
    db["user"] = make_user(intentos=3, bloqueado_hasta=hasta)
    with pytest.raises(AccountLocked) as exc:
        login.login(conn, "alice", "correcta-123", now=NOW)
    assert exc.value.status == 423
    assert exc.value.headers == {"Retry-After": "180"}
    assert exc.value.details == {"bloqueado_hasta": "2026-12-14T12:03:00.000Z"}
    assert db["login_state"] == []
    assert db["sessions"] == []


def test_tras_el_bloqueo_se_puede_entrar(conn, db):
    db["user"] = make_user(intentos=3, bloqueado_hasta=NOW - timedelta(seconds=1))
    result = login.login(conn, "alice", "correcta-123", now=NOW)
    assert result["usuario"]["id"] == 7
    assert db["login_state"] == [(7, 0, None)]


def test_tras_el_bloqueo_un_fallo_empieza_de_cero(conn, db):
    db["user"] = make_user(intentos=3, bloqueado_hasta=NOW - timedelta(seconds=1))
    with pytest.raises(InvalidCredentials):
        login.login(conn, "alice", "mala", now=NOW)
    assert db["login_state"] == [(7, 1, None)]


def test_login_hace_rollback_si_falla_la_bd(conn, db, monkeypatch):
    db["user"] = make_user()

    def boom(*args):
        raise RuntimeError("BD caída")

    monkeypatch.setattr(login, "insert_session", boom)
    with pytest.raises(RuntimeError):
        login.login(conn, "alice", "correcta-123", now=NOW)
    conn.rollback.assert_called_once()
    conn.commit.assert_not_called()


# --- SQL y handler --------------------------------------------------------------


def test_sql_parametrizado():
    from unittest.mock import MagicMock

    cur = MagicMock()
    malicioso = "alice' OR '1'='1"
    login.get_user(cur, malicioso)
    sql, params = cur.execute.call_args.args
    assert malicioso not in sql
    assert params == (malicioso,)
    assert "FOR UPDATE" in sql


def test_handler_responde_200_con_token(conn, db, monkeypatch):
    db["user"] = make_user()
    monkeypatch.setattr(login, "get_connection", lambda: conn)
    event = make_event("POST", body={"username": "alice", "password": "correcta-123"})
    response = login.lambda_handler(event, None)
    assert response["statusCode"] == 200
    body = json.loads(response["body"])
    assert set(body) == {"token", "expira_en", "usuario"}
    assert body["expira_en"].endswith("Z")


@pytest.mark.parametrize(
    ("event", "status"),
    [
        (make_event("GET"), 405),
        (make_event("POST", body="no json"), 400),
        (make_event("POST", body={"username": "alice", "password": "mala"}), 401),
    ],
)
def test_handler_errores(conn, db, monkeypatch, event, status):
    db["user"] = make_user()
    monkeypatch.setattr(login, "get_connection", lambda: conn)
    assert login.lambda_handler(event, None)["statusCode"] == status
