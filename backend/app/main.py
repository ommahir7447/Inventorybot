import logging

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app import whatsapp
from app.config import get_settings
from app.db import SessionLocal, get_db
from app.messages import record_inbound, record_outbound

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("kirana")

app = FastAPI(title="Kirana WhatsApp Bot")


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/webhook", response_class=PlainTextResponse)
def verify_webhook(
    mode: str = Query("", alias="hub.mode"),
    token: str = Query("", alias="hub.verify_token"),
    challenge: str = Query("", alias="hub.challenge"),
):
    """Meta calls this once when you register the webhook URL."""
    if mode == "subscribe" and token == get_settings().whatsapp_verify_token:
        return challenge
    raise HTTPException(status_code=403, detail="Verification failed")


async def reply(to: str, body: str) -> None:
    """Send a reply and log it. Runs after the webhook has already returned 200."""
    out_id = await whatsapp.send_text(to, body)
    db = SessionLocal()
    try:
        record_outbound(db, out_id, to, body)
    finally:
        db.close()


def build_reply(msg: whatsapp.IncomingMessage) -> str:
    # Week 1: echo. Replaced by the order pipeline in weeks 3-5.
    if msg.type != "text":
        return "Please type your order as a text message 🙏"
    return f"You said: {msg.text}"


@app.post("/webhook")
async def receive_webhook(
    request: Request, background: BackgroundTasks, db: Session = Depends(get_db)
):
    raw = await request.body()
    secret = get_settings().whatsapp_app_secret
    if secret and not whatsapp.verify_signature(
        raw, request.headers.get("X-Hub-Signature-256"), secret
    ):
        raise HTTPException(status_code=401, detail="Bad signature")

    payload = await request.json()
    for msg in whatsapp.parse_incoming(payload):
        if not record_inbound(db, msg.wa_message_id, msg.from_phone, msg.text):
            log.info("Duplicate message %s skipped", msg.wa_message_id)
            continue
        log.info("From %s: %r", msg.from_phone, msg.text)
        background.add_task(reply, msg.from_phone, build_reply(msg))

    # Always 200 fast, or Meta keeps retrying.
    return {"status": "ok"}
