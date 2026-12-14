"""p3-social-upload-url: validación de la subida y POST prefirmado."""

import json
from datetime import timedelta

import pytest
from common.auth import User
from common.errors import BadRequest
from common.validation import MEDIA_RULES, MIB
from conftest import NOW, auth_headers, load_lambda, make_event

upload = load_lambda("p3-social-upload-url")
PNG = MEDIA_RULES["image/png"]


@pytest.mark.parametrize(
    ("tipo", "tamano", "ext"),
    [
        ("image/jpeg", 10 * MIB, "jpg"),
        ("image/png", 1, "png"),
        ("image/webp", 5 * MIB, "webp"),
        ("video/mp4", 50 * MIB, "mp4"),
    ],
)
def test_subida_valida(tipo, tamano, ext):
    rule = upload.validate_upload_request({"tipo": tipo, "tamano": tamano})
    assert rule.mime == tipo
    assert rule.extension == ext


@pytest.mark.parametrize(
    ("tipo", "tamano", "code"),
    [
        ("image/gif", 100, "tipo_no_permitido"),
        ("text/html", 100, "tipo_no_permitido"),
        (None, 100, "tipo_no_permitido"),
        ("image/png", 0, "tamano_invalido"),
        ("image/png", -1, "tamano_invalido"),
        ("image/png", "100", "tamano_invalido"),
        ("image/png", 1.5, "tamano_invalido"),
        ("image/png", True, "tamano_invalido"),
        ("image/jpeg", 10 * MIB + 1, "tamano_excedido"),
        ("video/mp4", 50 * MIB + 1, "tamano_excedido"),
    ],
)
def test_subida_invalida(tipo, tamano, code):
    with pytest.raises(BadRequest) as exc:
        upload.validate_upload_request({"tipo": tipo, "tamano": tamano})
    assert exc.value.code == code


def test_create_upload_impone_tipo_y_tamano(s3):
    s3.generate_presigned_post.return_value = {"url": "https://bucket", "fields": {"k": "v"}}
    result = upload.create_upload(s3, "p3-s3-test", 7, PNG, now=NOW)

    kwargs = s3.generate_presigned_post.call_args.kwargs
    assert kwargs["Bucket"] == "p3-s3-test"
    assert kwargs["Key"] == result["key"]
    assert kwargs["Fields"] == {"Content-Type": "image/png"}
    assert {"Content-Type": "image/png"} in kwargs["Conditions"]
    assert ["content-length-range", 1, 10 * MIB] in kwargs["Conditions"]
    assert kwargs["ExpiresIn"] == 300
    assert result["key"].startswith("users/7/")
    assert result["expira_en"] == NOW + timedelta(minutes=5)
    assert result["campos"] == {"k": "v"}


def test_handler_usa_el_usuario_del_token(conn, s3, monkeypatch):
    s3.generate_presigned_post.return_value = {"url": "https://bucket", "fields": {}}
    monkeypatch.setattr(upload, "get_connection", lambda: conn)
    monkeypatch.setattr(upload, "validate_session", lambda c, e: User(7, "alice"))
    monkeypatch.setattr(upload, "s3_client", lambda: s3)
    monkeypatch.setattr(upload, "bucket_name", lambda: "b")

    body = {"tipo": "image/png", "tamano": 100, "usuario_id": 1}
    event = make_event("POST", headers=auth_headers(), body=body)
    response = upload.lambda_handler(event, None)
    assert response["statusCode"] == 200
    assert json.loads(response["body"])["key"].startswith("users/7/")
