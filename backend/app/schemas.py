"""Pydantic request/response models."""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator

MAX_TEXT = 100_000
MessageId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_\-]{1,64}$")]
Label = Literal["spam", "ham"]


class PredictRequest(BaseModel):
    """Single email to classify (subject + body)."""

    text: str = Field(max_length=MAX_TEXT)

    @field_validator("text")
    @classmethod
    def not_blank(cls, v: str) -> str:
        """Reject empty input with a clear message."""
        if not v.strip():
            raise ValueError("Email text must not be empty.")
        return v


class PredictResponse(BaseModel):
    """Verdict for one email."""

    label: Label
    confidence: float
    spam_probability: float
    model: str
    latency_ms: float
    note: str | None = None


class BatchRequest(BaseModel):
    """Several emails to classify."""

    texts: list[Annotated[str, StringConstraints(max_length=MAX_TEXT)]] = Field(min_length=1, max_length=500)


class BatchResponse(BaseModel):
    """Verdicts in request order."""

    results: list[PredictResponse]


class OverTimePoint(BaseModel):
    """Detections for one day."""

    date: str
    spam: int
    ham: int


class StatsResponse(BaseModel):
    """Dashboard aggregates."""

    total_scanned: int
    spam_detected: int
    ham_detected: int
    spam_rate: float
    ham_rate: float
    avg_confidence: float
    over_time: list[OverTimePoint]


class HistoryItem(BaseModel):
    """One row in the history table."""

    id: int
    created_at: str
    source: str
    sender: str
    subject: str
    preview: str
    label: Label
    confidence: float
    spam_probability: float
    gmail_message_id: str | None = None


class HistoryPage(BaseModel):
    """A page of history rows."""

    items: list[HistoryItem]
    total: int
    page: int
    page_size: int
    pages: int


class GmailStatus(BaseModel):
    """Connection state for the sidebar pill and Settings."""

    connected: bool
    configured: bool
    email: str | None = None
    can_label: bool = False
    labeling_enabled: bool = False


class AuthUrlResponse(BaseModel):
    """Google consent URL."""

    url: str


class Verdict(BaseModel):
    """Compact verdict attached to inbox rows."""

    label: Label
    confidence: float
    spam_probability: float


class GmailMessage(BaseModel):
    """Message metadata for the inbox table."""

    id: str
    sender: str
    subject: str
    snippet: str
    date: str | None = None
    verdict: Verdict | None = None


class GmailMessagesResponse(BaseModel):
    """Inbox listing."""

    email: str
    messages: list[GmailMessage]


class ScanRequest(BaseModel):
    """Gmail message ids to scan."""

    message_ids: list[MessageId] = Field(min_length=1, max_length=100)


class ScanResultItem(BaseModel):
    """Per-message scan outcome."""

    id: str
    sender: str = ""
    subject: str = ""
    label: Label | None = None
    confidence: float | None = None
    spam_probability: float | None = None
    error: str | None = None


class ScanStats(BaseModel):
    """Aggregate for one scan request."""

    total: int
    spam: int
    ham: int
    errors: int
    avg_confidence: float


class ScanResponse(BaseModel):
    """Result of POST /gmail/scan."""

    scan_id: int
    results: list[ScanResultItem]
    stats: ScanStats


class LabelRequest(BaseModel):
    """Messages to move to Gmail spam."""

    message_ids: list[MessageId] = Field(min_length=1, max_length=100)


class LabelResponse(BaseModel):
    """How many messages were labelled."""

    labeled: int
    skipped: int


class ModelInfo(BaseModel):
    """Loaded model description."""

    loaded_path: str
    name: str
    vectorizer: str | None
    classifier: str
    sklearn_version: str
    source: str | None
    fallback_reason: str | None
    loaded_at: str | None
    file_size_bytes: int | None
    metrics: dict | None = None


class SettingsInfo(BaseModel):
    """Settings page payload (masked)."""

    model: ModelInfo
    env: dict[str, bool]
    gmail_configured: bool
    labeling_enabled: bool


class RetrainResponse(BaseModel):
    """Result of a manual retrain."""

    metrics: dict | None
    info: ModelInfo
