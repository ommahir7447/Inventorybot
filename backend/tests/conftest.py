import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy import create_engine

from app import main, whatsapp
from app.config import get_settings
from app.db import Base, get_db


@pytest.fixture
def db_session_factory():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)


@pytest.fixture
def sent(monkeypatch):
    """Capture outgoing WhatsApp replies instead of calling Meta."""
    out: list[tuple[str, str]] = []

    async def fake_send(to, body):
        out.append((to, body))
        return f"wamid.out{len(out)}"

    monkeypatch.setattr(whatsapp, "send_text", fake_send)
    return out


@pytest.fixture
def client(db_session_factory, sent, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "whatsapp_verify_token", "test-token")
    monkeypatch.setattr(settings, "whatsapp_app_secret", "")
    monkeypatch.setattr(settings, "anthropic_api_key", "")  # rule-based parser, no network
    monkeypatch.setattr(main, "SessionLocal", db_session_factory)

    def override_db():
        db = db_session_factory()
        try:
            yield db
        finally:
            db.close()

    main.app.dependency_overrides[get_db] = override_db
    yield TestClient(main.app)
    main.app.dependency_overrides.clear()
