"""Message log with duplicate protection."""

import uuid

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Direction, Message


def record_inbound(db: Session, wa_message_id: str, wa_phone: str, body: str) -> bool:
    """Log an incoming message. Returns False if we've already seen this id
    (Meta retries webhooks), so the caller can skip processing it again."""
    db.add(
        Message(
            wa_message_id=wa_message_id,
            wa_phone=wa_phone,
            direction=Direction.inbound,
            body=body,
        )
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return False
    return True


def record_outbound(db: Session, wa_message_id: str | None, wa_phone: str, body: str) -> None:
    db.add(
        Message(
            # dry-run replies have no Meta id; give them a local one
            wa_message_id=wa_message_id or f"local-{uuid.uuid4()}",
            wa_phone=wa_phone,
            direction=Direction.outbound,
            body=body,
        )
    )
    db.commit()
