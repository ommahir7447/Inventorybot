"""Thin client for the WhatsApp Cloud API plus webhook helpers."""

import hashlib
import hmac
import logging
from dataclasses import dataclass

import httpx

from app.config import get_settings

log = logging.getLogger(__name__)


@dataclass
class IncomingMessage:
    wa_message_id: str
    from_phone: str
    type: str  # text, image, audio, interactive, ...
    text: str  # empty for non-text messages
    profile_name: str | None = None


def verify_signature(raw_body: bytes, header: str | None, app_secret: str) -> bool:
    """Check Meta's X-Hub-Signature-256 header ("sha256=<hex>")."""
    if not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(app_secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.removeprefix("sha256="))


def parse_incoming(payload: dict) -> list[IncomingMessage]:
    """Pull customer messages out of a webhook payload. Ignores status updates."""
    out: list[IncomingMessage] = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            names = {
                c.get("wa_id"): c.get("profile", {}).get("name")
                for c in value.get("contacts", [])
            }
            for msg in value.get("messages", []):
                mtype = msg.get("type", "")
                text = ""
                if mtype == "text":
                    text = msg.get("text", {}).get("body", "")
                elif mtype == "interactive":
                    inter = msg.get("interactive", {})
                    reply = inter.get("button_reply") or inter.get("list_reply") or {}
                    text = reply.get("id", "")
                out.append(
                    IncomingMessage(
                        wa_message_id=msg["id"],
                        from_phone=msg["from"],
                        type=mtype,
                        text=text,
                        profile_name=names.get(msg["from"]),
                    )
                )
    return out


async def send_text(to: str, body: str) -> str | None:
    """Send a text reply. Returns the outbound message id, or None in dry-run mode."""
    s = get_settings()
    if not s.whatsapp_token or not s.whatsapp_phone_number_id:
        log.warning("WhatsApp not configured; dry-run reply to %s: %s", to, body)
        return None

    url = f"https://graph.facebook.com/{s.graph_api_version}/{s.whatsapp_phone_number_id}/messages"
    payload = {
        "messaging_product": "whatsapp",
        "to": to,
        "type": "text",
        "text": {"body": body},
    }
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.post(
            url, json=payload, headers={"Authorization": f"Bearer {s.whatsapp_token}"}
        )
    if resp.status_code >= 400:
        log.error("WhatsApp send failed (%s): %s", resp.status_code, resp.text)
        return None
    return resp.json().get("messages", [{}])[0].get("id")
