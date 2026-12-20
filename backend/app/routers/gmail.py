"""Gmail OAuth, inbox listing, scanning and labeling. All Google calls stay server-side."""
from __future__ import annotations

import re
import secrets
from datetime import timedelta
from time import perf_counter
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import gmail_service, model
from ..config import get_settings
from ..db import Email, GmailAccount, OAuthState, Prediction, create_scan, get_db, save_prediction, utcnow
from ..gmail_service import GmailError
from ..schemas import (
    AuthUrlResponse,
    GmailMessage,
    GmailMessagesResponse,
    GmailStatus,
    LabelRequest,
    LabelResponse,
    ScanRequest,
    ScanResponse,
    ScanResultItem,
    ScanStats,
    Verdict,
)

router = APIRouter(prefix="/gmail", tags=["gmail"])

COOKIE = "sg_sid"
_SID = re.compile(r"^[A-Za-z0-9_\-]{32,64}$")
STATE_TTL = timedelta(minutes=10)


def get_session_id(request: Request, response: Response) -> str:
    """Return the browser session id, issuing an HttpOnly cookie if absent."""
    sid = request.cookies.get(COOKIE)
    if sid and _SID.fullmatch(sid):
        return sid
    sid = secrets.token_urlsafe(32)
    response.set_cookie(
        COOKIE,
        sid,
        httponly=True,
        samesite="lax",
        secure=get_settings().google_redirect_uri.startswith("https://"),
        max_age=60 * 60 * 24 * 30,
        path="/",
    )
    return sid


def _require_account(db: Session, sid: str) -> GmailAccount:
    account = gmail_service.get_account(db, sid)
    if account is None:
        raise HTTPException(status_code=401, detail="Gmail is not connected.")
    return account


def _creds(db: Session, account: GmailAccount):
    try:
        return gmail_service.get_credentials(db, account)
    except GmailError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/status", response_model=GmailStatus)
def status(sid: str = Depends(get_session_id), db: Session = Depends(get_db)) -> GmailStatus:
    """Connection state (no network call to Google)."""
    s = get_settings()
    account = gmail_service.get_account(db, sid)
    return GmailStatus(
        connected=account is not None,
        configured=s.gmail_configured,
        email=account.email if account else None,
        can_label=bool(account and gmail_service.can_label(account)),
        labeling_enabled=s.enable_gmail_labeling,
    )


@router.get("/auth-url", response_model=AuthUrlResponse)
def auth_url(sid: str = Depends(get_session_id), db: Session = Depends(get_db)) -> AuthUrlResponse:
    """Create the Google consent URL and remember the CSRF state for this session."""
    try:
        url, state, verifier = gmail_service.create_auth_url()
    except GmailError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    cutoff = utcnow() - STATE_TTL
    for stale in db.scalars(select(OAuthState).where(OAuthState.created_at < cutoff)):
        db.delete(stale)
    db.add(OAuthState(state=state, session_id=sid, code_verifier=verifier))
    db.commit()
    return AuthUrlResponse(url=url)


@router.get("/callback")
def callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    db: Session = Depends(get_db),
) -> RedirectResponse:
    """OAuth redirect target: validates state, stores the token server-side, returns to the SPA."""

    def back(**params: str | int) -> RedirectResponse:
        return RedirectResponse(f"/static/index.html#/scan-inbox?{urlencode(params)}", status_code=303)

    sid = request.cookies.get(COOKIE)
    if error:
        return back(error="Google sign-in was cancelled or denied.")
    if not (code and state and sid):
        return back(error="Invalid OAuth callback. Please try again.")
    row = db.get(OAuthState, state)
    created = row.created_at.replace(tzinfo=row.created_at.tzinfo or utcnow().tzinfo) if row else None
    if row is None or not secrets.compare_digest(row.session_id, sid) or (utcnow() - created) > STATE_TTL:
        return back(error="Sign-in session expired or invalid. Please try again.")
    verifier = row.code_verifier
    db.delete(row)
    db.commit()
    try:
        creds = gmail_service.exchange_code(code, state, verifier)
        email = gmail_service.get_profile_email(creds)
    except GmailError as exc:
        return back(error=str(exc))
    gmail_service.save_account(db, sid, email, creds)
    db.commit()
    return back(connected=1)


@router.get("/messages", response_model=GmailMessagesResponse)
def messages(
    max_results: int = Query(50, ge=1, le=100),
    q: str = Query("in:inbox", max_length=200),
    sid: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> GmailMessagesResponse:
    """List message metadata; attaches earlier verdicts when the message was scanned before."""
    account = _require_account(db, sid)
    creds = _creds(db, account)
    try:
        items = gmail_service.list_messages(creds, max_results, q)
    except GmailError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    verdicts: dict[str, Verdict] = {}
    ids = [i["id"] for i in items]
    if ids:
        rows = db.execute(
            select(Email.gmail_message_id, Prediction)
            .join(Prediction, Prediction.email_id == Email.id)
            .where(Email.gmail_message_id.in_(ids))
            .order_by(Prediction.id)
        )
        for mid, pred in rows:
            verdicts[mid] = Verdict(label=pred.label, confidence=pred.confidence, spam_probability=pred.spam_probability)
    return GmailMessagesResponse(
        email=account.email,
        messages=[GmailMessage(**i, verdict=verdicts.get(i["id"])) for i in items],
    )


@router.post("/scan", response_model=ScanResponse)
def scan(body: ScanRequest, sid: str = Depends(get_session_id), db: Session = Depends(get_db)) -> ScanResponse:
    """Fetch full bodies, classify each message, persist and return verdicts plus aggregates."""
    account = _require_account(db, sid)
    creds = _creds(db, account)
    name = model.model_name()
    scan_row = create_scan(db, "gmail")
    results: list[ScanResultItem] = []

    for mid in dict.fromkeys(body.message_ids):
        try:
            msg = gmail_service.get_message(creds, mid)
        except gmail_service.GmailAuthError as exc:
            db.rollback()
            raise HTTPException(status_code=401, detail=str(exc)) from exc
        except GmailError as exc:
            results.append(ScanResultItem(id=mid, error=str(exc)))
            continue
        start = perf_counter()
        verdict = dict(model.predict(msg["text"]))
        latency = round((perf_counter() - start) * 1000, 2)
        save_prediction(
            db,
            scan_id=scan_row.id,
            text=msg["text"],
            result=verdict,
            model_name=name,
            latency_ms=latency,
            sender=msg["sender"],
            subject=msg["subject"],
            snippet=msg["snippet"],
            gmail_message_id=mid,
        )
        results.append(
            ScanResultItem(
                id=mid,
                sender=msg["sender"],
                subject=msg["subject"],
                label=verdict["label"],
                confidence=verdict["confidence"],
                spam_probability=verdict["spam_probability"],
            )
        )
    db.commit()

    ok = [r for r in results if r.label]
    stats = ScanStats(
        total=len(results),
        spam=sum(r.label == "spam" for r in ok),
        ham=sum(r.label == "ham" for r in ok),
        errors=len(results) - len(ok),
        avg_confidence=round(sum(r.confidence or 0 for r in ok) / len(ok), 4) if ok else 0.0,
    )
    return ScanResponse(scan_id=scan_row.id, results=results, stats=stats)


@router.post("/label-spam", response_model=LabelResponse)
def label_spam(body: LabelRequest, sid: str = Depends(get_session_id), db: Session = Depends(get_db)) -> LabelResponse:
    """Move messages the model flagged as spam to Gmail's SPAM label (needs gmail.modify)."""
    account = _require_account(db, sid)
    if not gmail_service.can_label(account):
        raise HTTPException(
            status_code=403,
            detail="Labeling needs the gmail.modify scope. Set ENABLE_GMAIL_LABELING=true and reconnect Gmail.",
        )
    flagged: list[str] = []
    for mid in dict.fromkeys(body.message_ids):
        latest = db.scalar(
            select(Prediction.label)
            .join(Email, Email.id == Prediction.email_id)
            .where(Email.gmail_message_id == mid)
            .order_by(Prediction.id.desc())
            .limit(1)
        )
        if latest == "spam":
            flagged.append(mid)
    if flagged:
        try:
            gmail_service.move_to_spam(_creds(db, account), flagged)
        except GmailError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    return LabelResponse(labeled=len(flagged), skipped=len(set(body.message_ids)) - len(flagged))


@router.post("/disconnect", response_model=GmailStatus)
def disconnect(sid: str = Depends(get_session_id), db: Session = Depends(get_db)) -> GmailStatus:
    """Revoke the token at Google and delete it locally."""
    account = gmail_service.get_account(db, sid)
    if account is not None:
        gmail_service.revoke(db, account)
    s = get_settings()
    return GmailStatus(connected=False, configured=s.gmail_configured, labeling_enabled=s.enable_gmail_labeling)
