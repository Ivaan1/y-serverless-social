import pytest
from common import events
from common.errors import BadRequest, Unauthorized
from conftest import VALID_TOKEN, make_event


def test_get_method_en_mayusculas():
    assert events.get_method(make_event("post")) == "POST"
    assert events.get_method({}) == ""


def test_get_header_sin_distinguir_mayusculas():
    event = make_event(headers={"content-type": "application/json"})
    assert events.get_header(event, "Content-Type") == "application/json"
    assert events.get_header(event, "x-otra") is None


def test_get_query_param():
    assert events.get_query_param(make_event(query={"cursor": "abc"}), "cursor") == "abc"
    assert events.get_query_param(make_event(), "cursor") is None


def test_get_json_body_texto_plano():
    assert events.get_json_body(make_event("POST", body={"a": 1})) == {"a": 1}


def test_get_json_body_base64_y_unicode():
    event = make_event("POST", body={"texto": "¡hola 🐦!"}, base64_body=True)
    assert events.get_json_body(event) == {"texto": "¡hola 🐦!"}


@pytest.mark.parametrize(
    "event",
    [
        make_event("POST"),
        make_event("POST", body=""),
        make_event("POST", body="no es json"),
        make_event("POST", body="[1, 2]"),
        make_event("POST", body='"cadena"'),
        {**make_event("POST", body="%%%"), "isBase64Encoded": True},
        make_event("POST", body={"x": "a" * events.MAX_BODY_BYTES}),
    ],
)
def test_get_json_body_invalido(event):
    with pytest.raises(BadRequest):
        events.get_json_body(event)


def test_get_bearer_token():
    event = make_event(headers={"authorization": f"Bearer {VALID_TOKEN}"})
    assert events.get_bearer_token(event) == VALID_TOKEN


def test_get_bearer_token_esquema_sin_distinguir_mayusculas():
    event = make_event(headers={"authorization": f"bearer {VALID_TOKEN}"})
    assert events.get_bearer_token(event) == VALID_TOKEN


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"authorization": ""},
        {"authorization": VALID_TOKEN},
        {"authorization": f"Basic {VALID_TOKEN}"},
        {"authorization": "Bearer corto"},
        {"authorization": "Bearer " + "A" * 129},
        {"authorization": "Bearer " + "A" * 40 + "'; --"},
    ],
)
def test_get_bearer_token_invalido(headers):
    with pytest.raises(Unauthorized):
        events.get_bearer_token(make_event(headers=headers))
