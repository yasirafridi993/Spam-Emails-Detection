"""SQLite persistence: Scan, Email, Prediction, plus Gmail account/OAuth state tables."""
from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker

from .config import get_settings

MAX_STORED_TEXT = 20_000


def utcnow() -> datetime:
    """Current UTC time (timezone-aware)."""
    return datetime.now(timezone.utc)


def iso(dt: datetime | None) -> str | None:
    """ISO-8601 string in UTC; SQLite returns naive datetimes, which are UTC by convention."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


class Base(DeclarativeBase):
    """Declarative base."""


class Scan(Base):
    """One scanning action (single test, batch, or Gmail scan)."""

    __tablename__ = "scans"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(20), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    emails: Mapped[list["Email"]] = relationship(back_populates="scan", cascade="all, delete-orphan")


class Email(Base):
    """An email that was classified."""

    __tablename__ = "emails"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    scan_id: Mapped[int] = mapped_column(ForeignKey("scans.id", ondelete="CASCADE"), index=True)
    gmail_message_id: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    sender: Mapped[str] = mapped_column(String(400), default="")
    subject: Mapped[str] = mapped_column(String(1000), default="")
    snippet: Mapped[str] = mapped_column(String(600), default="")
    text: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    scan: Mapped[Scan] = relationship(back_populates="emails")
    predictions: Mapped[list["Prediction"]] = relationship(back_populates="email", cascade="all, delete-orphan")


class Prediction(Base):
    """A model verdict for an email."""

    __tablename__ = "predictions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email_id: Mapped[int] = mapped_column(ForeignKey("emails.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(4), index=True)
    confidence: Mapped[float] = mapped_column(Float)
    spam_probability: Mapped[float] = mapped_column(Float)
    model_name: Mapped[str] = mapped_column(String(200), default="")
    latency_ms: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    email: Mapped[Email] = relationship(back_populates="predictions")


class GmailAccount(Base):
    """Encrypted Gmail OAuth token, keyed by browser session id. Never sent to the browser."""

    __tablename__ = "gmail_accounts"
    session_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    email: Mapped[str] = mapped_column(String(320), default="")
    token_encrypted: Mapped[str] = mapped_column(Text)
    scopes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class OAuthState(Base):
    """Pending OAuth handshake: CSRF state and PKCE verifier."""

    __tablename__ = "oauth_states"
    state: Mapped[str] = mapped_column(String(128), primary_key=True)
    session_id: Mapped[str] = mapped_column(String(64), index=True)
    code_verifier: Mapped[str | None] = mapped_column(String(256), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


_settings = get_settings()
engine = create_engine(_settings.db_url, connect_args={"check_same_thread": False}, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def init_db() -> None:
    """Create tables if they do not exist."""
    Base.metadata.create_all(engine)


def get_db() -> Iterator[Session]:
    """FastAPI dependency yielding a session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def create_scan(db: Session, source: str) -> Scan:
    """Insert a Scan row and flush to obtain its id."""
    scan = Scan(source=source)
    db.add(scan)
    db.flush()
    return scan


def save_prediction(
    db: Session,
    *,
    scan_id: int,
    text: str,
    result: dict,
    model_name: str,
    latency_ms: float,
    sender: str = "",
    subject: str = "",
    snippet: str = "",
    gmail_message_id: str | None = None,
) -> Prediction:
    """Persist an Email and its Prediction (caller commits)."""
    email = Email(
        scan_id=scan_id,
        gmail_message_id=gmail_message_id,
        sender=sender[:400],
        subject=subject[:1000],
        snippet=snippet[:600],
        text=text[:MAX_STORED_TEXT],
    )
    db.add(email)
    db.flush()
    pred = Prediction(
        email_id=email.id,
        label=result["label"],
        confidence=result["confidence"],
        spam_probability=result["spam_probability"],
        model_name=model_name[:200],
        latency_ms=latency_ms,
    )
    db.add(pred)
    db.flush()
    return pred
