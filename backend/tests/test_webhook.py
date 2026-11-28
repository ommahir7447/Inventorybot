import hashlib
import hmac
import json

from sqlalchemy import select

from app.config import get_settings
from app.models import Direction, Message


def text_payload(msg_id: str, body: str, phone: str = "919800000001") -> dict:
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "contacts": [{"wa_id": phone, "profile": {"name": "Ravi"}}],
                            "messages": [
                                {"id": msg_id, "from": phone, "type": "text", "text": {"body": body}}
                            ],
                        },
                    }
                ]
            }
        ],
    }


def test_verify_ok(client):
    r = client.get(
        "/webhook",
        params={"hub.mode": "subscribe", "hub.verify_token": "test-token", "hub.challenge": "123"},
    )
    assert r.status_code == 200
    assert r.text == "123"


def test_verify_wrong_token(client):
    r = client.get(
        "/webhook",
        params={"hub.mode": "subscribe", "hub.verify_token": "nope", "hub.challenge": "123"},
    )
    assert r.status_code == 403


def test_order_is_parsed_and_logged(client, sent, db_session_factory):
    r = client.post("/webhook", json=text_payload("wamid.A", "2 kg atta, maggi 4 packet"))
    assert r.status_code == 200
    expected = "I understood:\n• atta — 2 kg\n• maggi — 4 pcs"
    assert sent == [("919800000001", expected)]

    db = db_session_factory()
    rows = db.scalars(select(Message).order_by(Message.id)).all()
    assert [(m.direction, m.body) for m in rows] == [
        (Direction.inbound, "2 kg atta, maggi 4 packet"),
        (Direction.outbound, expected),
    ]


def test_greeting_gets_help_text(client, sent):
    client.post("/webhook", json=text_payload("wamid.HI", "hello bhaiya"))
    assert sent[0][1].startswith("Namaste")


def test_vague_quantity_is_asked_not_guessed(client, sent):
    client.post("/webhook", json=text_payload("wamid.V", "thoda dhaniya"))
    assert "how much?" in sent[0][1]


def test_parse_endpoint(client):
    r = client.post("/parse", json={"text": "ek dozen ande, deliver after 6pm"})
    body = r.json()
    assert body["source"] == "rules"
    assert body["items"][0]["qty"] == 1 and body["items"][0]["unit"] == "dozen"
    assert body["notes"] == "deliver after 6pm"


def test_duplicate_delivery_is_ignored(client, sent):
    payload = text_payload("wamid.DUP", "hello")
    client.post("/webhook", json=payload)
    client.post("/webhook", json=payload)  # Meta retry
    assert len(sent) == 1


def test_status_updates_are_ignored(client, sent):
    payload = {"entry": [{"changes": [{"value": {"statuses": [{"id": "x", "status": "read"}]}}]}]}
    assert client.post("/webhook", json=payload).status_code == 200
    assert sent == []


def test_image_gets_type_your_order(client, sent):
    payload = text_payload("wamid.IMG", "")
    msg = payload["entry"][0]["changes"][0]["value"]["messages"][0]
    msg["type"] = "image"
    msg.pop("text")
    client.post("/webhook", json=payload)
    assert "type your order" in sent[0][1]


def test_signature_required_when_secret_set(client, sent, monkeypatch):
    monkeypatch.setattr(get_settings(), "whatsapp_app_secret", "s3cret")
    body = json.dumps(text_payload("wamid.SIG", "hi")).encode()

    bad = client.post("/webhook", content=body, headers={"Content-Type": "application/json"})
    assert bad.status_code == 401

    sig = "sha256=" + hmac.new(b"s3cret", body, hashlib.sha256).hexdigest()
    good = client.post(
        "/webhook",
        content=body,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": sig},
    )
    assert good.status_code == 200
    assert len(sent) == 1
