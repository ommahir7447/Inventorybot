import logging

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app import whatsapp
from app.config import get_settings
from app.db import SessionLocal, get_db
from app.extraction import Extraction, get_extractor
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


class ParseRequest(BaseModel):
    text: str


@app.post("/parse")
async def parse_order(req: ParseRequest):
    """Debug endpoint: paste a messy order, get clean JSON back."""
    res = await run_in_threadpool(get_extractor().extract, req.text)
    return {
        "source": res.source,
        "latency_ms": res.latency_ms,
        "tokens": {"input": res.input_tokens, "output": res.output_tokens},
        "errors": res.errors,
        **res.extraction.model_dump(),
    }


def format_extraction(ext: Extraction) -> str:
    # Week 3: show what we understood. Becomes the itemised bill in week 4.
    if ext.not_an_order or not ext.items:
        return "Namaste 🙏 Send your order like: 2 kg atta, 1 amul butter, 4 maggi"
    lines = ["I understood:"]
    for it in ext.items:
        qty = "? (how much?)" if it.qty is None else f"{it.qty:g} {it.unit or ''}".strip()
        brand = f" ({it.brand})" if it.brand and it.brand != it.name else ""
        size = f" {it.size}" if it.size else ""
        lines.append(f"• {it.name}{brand}{size} — {qty}")
    if ext.notes:
        lines.append(f"Note: {ext.notes}")
    return "\n".join(lines)


async def handle_message(msg: whatsapp.IncomingMessage) -> None:
    """Runs after the webhook has already returned 200."""
    if msg.type != "text":
        body = "Please type your order as a text message 🙏"
    else:
        res = await run_in_threadpool(get_extractor().extract, msg.text)
        log.info("Parsed via %s in %sms: %s", res.source, res.latency_ms, res.extraction)
        body = format_extraction(res.extraction)
    await reply(msg.from_phone, body)


async def reply(to: str, body: str) -> None:
    out_id = await whatsapp.send_text(to, body)
    db = SessionLocal()
    try:
        record_outbound(db, out_id, to, body)
    finally:
        db.close()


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
        background.add_task(handle_message, msg)

    # Always 200 fast, or Meta keeps retrying.
    return {"status": "ok"}
