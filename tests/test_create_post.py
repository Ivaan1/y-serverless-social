"""p3-social-create-post: texto, verificación del adjunto e inserción."""

import io
import json

import pytest
from botocore.exceptions import ClientError
from common.auth import User
from common.errors import BadRequest
from common.validation import MEDIA_RULES, MIB
from conftest import NOW, auth_headers, load_lambda, make_event

create = load_lambda("p3-social-create-post")
ALICE = User(7, "alice")
PNG = MEDIA_RULES["image/png"]
KEY = "users/7/" + "a" * 32 + ".png"

MAGIC = {
    "image/jpeg": b"\xff\xd8\xff\xe0" + b"\x00" * 12,
    "image/png": b"\x89PNG\r\n\x1a\n" + b"\x00" * 8,
    "image/webp": b"RIFF\x00\x00\x00\x00WEBPVP8 ",
    "video/mp4": b"\x00\x00\x00\x20ftypisom" + b"\x00" * 4,
}


# --- texto ----------------------------------------------------------------------


def test_texto_se_recorta():
    assert create.validate_post_text("  hola  ") == "hola"


def test_texto_de_1000_caracteres_es_valido():
    assert len(create.validate_post_text("ñ" * 1000)) == 1000


@pytest.mark.parametrize("value", [None, 5, "", "   \n\t", "x" * 1001])
def test_texto_invalido(value):
    with pytest.raises(BadRequest) as exc:
        create.validate_post_text(value)
    assert exc.value.code == "texto_invalido"


# --- magic bytes ----------------------------------------------------------------


@pytest.mark.parametrize(("mime", "head"), MAGIC.items())
def test_sniff_mime(mime, head):
    assert create.sniff_mime(head) == mime


@pytest.mark.parametrize("head", [b"", b"<html><script>", b"GIF89a" + b"\x00" * 10])
def test_sniff_mime_desconocido(head):
    assert create.sniff_mime(head) is None


# --- verificación del adjunto ---------------------------------------------------


def configure_object(s3, *, content_type="image/png", length=1024, head=MAGIC["image/png"]):
    s3.head_object.return_value = {"ContentType": content_type, "ContentLength": length}
    s3.get_object.return_value = {"Body": io.BytesIO(head)}


def test_verify_attachment_correcto(s3):
    configure_object(s3)
    assert create.verify_attachment(s3, "b", KEY, 7) is PNG
    s3.head_object.assert_called_once_with(Bucket="b", Key=KEY)
    assert s3.get_object.call_args.kwargs["Range"] == "bytes=0-15"


def test_verify_attachment_ajeno_no_consulta_s3(s3):
    with pytest.raises(BadRequest) as exc:
        create.verify_attachment(s3, "b", KEY, 8)
    assert exc.value.code == "adjunto_ajeno"
    s3.head_object.assert_not_called()


def test_verify_attachment_inexistente(s3):
    s3.head_object.side_effect = ClientError({"Error": {"Code": "404"}}, "HeadObject")
    with pytest.raises(BadRequest) as exc:
        create.verify_attachment(s3, "b", KEY, 7)
    assert exc.value.code == "adjunto_inexistente"


def test_verify_attachment_otros_errores_de_s3_se_propagan(s3):
    s3.head_object.side_effect = ClientError({"Error": {"Code": "403"}}, "HeadObject")
    with pytest.raises(ClientError):
        create.verify_attachment(s3, "b", KEY, 7)


@pytest.mark.parametrize(
    "overrides",
    [
        {"content_type": "image/jpeg"},
        {"content_type": "text/html"},
        {"length": 0},
        {"length": 10 * MIB + 1},
        {"head": MAGIC["image/jpeg"]},
        {"head": b"<svg onload=alert(1)>"},
    ],
)
def test_verify_attachment_tipo_tamano_o_contenido_incorrecto(s3, overrides):
    configure_object(s3, **overrides)
    with pytest.raises(BadRequest) as exc:
        create.verify_attachment(s3, "b", KEY, 7)
    assert exc.value.code == "adjunto_invalido"


# --- create_post ----------------------------------------------------------------


@pytest.fixture
def cur(conn):
    conn.cursor_mock.lastrowid = 99
    return conn.cursor_mock


def test_crear_publicacion_de_texto(conn, s3, cur):
    result = create.create_post(conn, s3, "b", ALICE, {"texto": "  hola  "}, now=NOW)
    sql, params = cur.execute.call_args.args
    assert params == (7, "hola", None, None, NOW)
    assert "hola" not in sql
    assert result == {"id": 99, "texto": "hola", "media_tipo": None, "creado_en": NOW}


def test_crear_publicacion_con_adjunto(conn, s3, cur):
    configure_object(s3)
    result = create.create_post(conn, s3, "b", ALICE, {"texto": "foto", "media_key": KEY}, now=NOW)
    assert cur.execute.call_args.args[1] == (7, "foto", KEY, "image/png", NOW)
    assert result["media_tipo"] == "image/png"
    assert "media_key" not in result


def test_crear_publicacion_ignora_usuario_id_del_cliente(conn, s3, cur):
    create.create_post(conn, s3, "b", ALICE, {"texto": "hola", "usuario_id": 1}, now=NOW)
    assert cur.execute.call_args.args[1][0] == 7


def test_adjunto_ajeno_no_inserta(conn, s3, cur):
    ajena = "users/8/" + "a" * 32 + ".png"
    with pytest.raises(BadRequest) as exc:
        create.create_post(conn, s3, "b", ALICE, {"texto": "x", "media_key": ajena}, now=NOW)
    assert exc.value.code == "adjunto_ajeno"
    cur.execute.assert_not_called()


def test_texto_invalido_no_inserta(conn, s3, cur):
    with pytest.raises(BadRequest):
        create.create_post(conn, s3, "b", ALICE, {"texto": "x" * 1001}, now=NOW)
    cur.execute.assert_not_called()


def test_handler_responde_201(conn, s3, cur, monkeypatch):
    monkeypatch.setattr(create, "get_connection", lambda: conn)
    monkeypatch.setattr(create, "validate_session", lambda c, e: ALICE)
    monkeypatch.setattr(create, "s3_client", lambda: s3)
    monkeypatch.setattr(create, "bucket_name", lambda: "b")
    event = make_event("POST", headers=auth_headers(), body={"texto": "hola"})
    response = create.lambda_handler(event, None)
    assert response["statusCode"] == 201
    assert json.loads(response["body"])["publicacion"]["id"] == 99
