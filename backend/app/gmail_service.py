from __future__ import annotations
import base64
import hashlib
import html
import json
import logging
import re
from datetime import datetime, timezone
from typing import Any
import requests
from cryptography.fernet import Fernet, InvalidToken
from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from sqlalchemy.orm import Session

from .config import GMAIL_MODIFY, get_settings
from .db import GmailAccount, utcnow

logger = logging.getLogger("spamguard.gmail")

AUTH_URI = "https://accounts.google.com/o/oauth2/auth"
TOKEN_URI = "https://oauth2.googleapis.com/token"
REVOKE_URI = "https://oauth2.googleapis.com/revoke"
MAX_BODY_CHARS = 20_000


class GmailError(Exception):
    """Gmail/OAuth failure with an HTTP status suitable for the client."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


class GmailAuthError(GmailError):
    """The stored authorization is missing, revoked or expired."""

    def __init__(self, message: str = "Gmail authorization expired. Please reconnect Gmail.") -> None:
        super().__init__(message, 401)


# ---------------------------------------------------------------- OAuth flow
def _flow(*, state: str | None = None, code_verifier: str | None = None) -> Flow:
    s = get_settings()
    if not s.gmail_configured:
        raise GmailError("Gmail OAuth is not configured. Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env.", 503)
    config = {
        "web": {
            "client_id": s.google_client_id,
            "client_secret": s.google_client_secret,
            "auth_uri": AUTH_URI,
            "token_uri": TOKEN_URI,
            "redirect_uris": [s.google_redirect_uri],
        }
    }
    return Flow.from_client_config(
        config,
        scopes=s.gmail_scopes,
        state=state,
        redirect_uri=s.google_redirect_uri,
        code_verifier=code_verifier,
    )


def create_auth_url() -> tuple[str, str, str | None]:
    """Return ``(consent_url, state, pkce_verifier)``."""
    flow = _flow()
    url, state = flow.authorization_url(access_type="offline", prompt="consent")
    return url, state, getattr(flow, "code_verifier", None)


def exchange_code(code: str, state: str, code_verifier: str | None) -> Credentials:
    """Exchange the authorization code for credentials."""
    flow = _flow(state=state, code_verifier=code_verifier)
    try:
        flow.fetch_token(code=code)
    except Exception as exc:  # noqa: BLE001
        logger.warning("OAuth token exchange failed: %s", exc)
        raise GmailError("Google rejected the authorization code. Please try connecting again.", 400) from exc
    return flow.credentials


# ------------------------------------------------------------ token storage
def _fernet() -> Fernet:
    key = base64.urlsafe_b64encode(hashlib.sha256(get_settings().effective_secret_key.encode()).digest())
    return Fernet(key)


def _encode(creds: Credentials) -> str:
    payload = {
        "token": creds.token,
        "refresh_token": creds.refresh_token,
        "expiry": creds.expiry.isoformat() if creds.expiry else None,
    }
    return _fernet().encrypt(json.dumps(payload).encode()).decode()


def _decode(blob: str, scopes: list[str]) -> Credentials:
    s = get_settings()
    data = json.loads(_fernet().decrypt(blob.encode()))
    expiry = datetime.fromisoformat(data["expiry"]) if data.get("expiry") else None
    if expiry is not None and expiry.tzinfo is not None:
        expiry = expiry.astimezone(timezone.utc).replace(tzinfo=None)
    return Credentials(
        token=data.get("token"),
        refresh_token=data.get("refresh_token"),
        token_uri=TOKEN_URI,
        client_id=s.google_client_id,
        client_secret=s.google_client_secret,
        scopes=scopes,
        expiry=expiry,
    )


def get_account(db: Session, session_id: str) -> GmailAccount | None:
<<<<<<< HEAD
    """Return the exact browser account, or the one local account if the browser cookie changed."""
    account = db.get(GmailAccount, session_id)
    if account is not None:
        return account
    return db.query(GmailAccount).order_by(GmailAccount.updated_at.desc()).first()
=======
    """Return the stored account for a browser session."""
    account = db.get(GmailAccount, session_id)
    if account is not None:
        return account

    # The app can be opened through localhost or 127.0.0.1. Those hosts have
    # separate browser cookies, so reuse the single local account as a fallback.
    accounts = db.query(GmailAccount).limit(2).all()
    return accounts[0] if len(accounts) == 1 else None
>>>>>>> 3d0616339118e7ff13562fdc80f79db4526fc7d6


def save_account(db: Session, session_id: str, email: str, creds: Credentials) -> GmailAccount:
    """Insert or replace the stored token for a session (caller commits)."""
    account = db.get(GmailAccount, session_id)
    if account is None:
        account = db.query(GmailAccount).order_by(GmailAccount.updated_at.desc()).first()
    existing_refresh = None
    if account is not None:
        try:
            existing_refresh = json.loads(_fernet().decrypt(account.token_encrypted.encode())).get("refresh_token")
        except (InvalidToken, ValueError):
            existing_refresh = None
    if not creds.refresh_token and existing_refresh:
        creds.refresh_token = existing_refresh
    if account is None:
        account = GmailAccount(session_id=session_id)
        db.add(account)
    account.email = email
    account.token_encrypted = _encode(creds)
    account.scopes = " ".join(creds.scopes or get_settings().gmail_scopes)
    account.updated_at = utcnow()
    return account


def can_label(account: GmailAccount) -> bool:
    """True when the granted scopes include gmail.modify."""
    return GMAIL_MODIFY in account.scopes.split()


def get_credentials(db: Session, account: GmailAccount) -> Credentials:
    """Decrypt and (if needed) refresh credentials. Drops the account if it can no longer be used."""
    scopes = account.scopes.split() or get_settings().gmail_scopes
    try:
        creds = _decode(account.token_encrypted, scopes)
    except (InvalidToken, ValueError, KeyError):
        db.delete(account)
        db.commit()
        raise GmailAuthError("Stored Gmail token could not be read. Please reconnect Gmail.")
    if not creds.valid:
        if not creds.refresh_token:
            db.delete(account)
            db.commit()
            raise GmailAuthError()
        try:
            creds.refresh(GoogleRequest())
        except RefreshError:
            db.delete(account)
            db.commit()
            raise GmailAuthError() from None
        except Exception as exc:  # noqa: BLE001
            raise GmailError("Could not reach Google to refresh the Gmail session.", 502) from exc
        account.token_encrypted = _encode(creds)
        account.updated_at = utcnow()
        db.commit()
    return creds


def revoke(db: Session, account: GmailAccount) -> None:
    """Best-effort token revocation at Google, then delete the local record."""
    try:
        data = json.loads(_fernet().decrypt(account.token_encrypted.encode()))
        token = data.get("refresh_token") or data.get("token")
        if token:
            requests.post(REVOKE_URI, params={"token": token}, timeout=10)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Token revocation failed (continuing): %s", exc)
    db.delete(account)
    db.commit()


# ---------------------------------------------------------------- Gmail API
def _service(creds: Credentials) -> Any:
    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def _call(fn):
    """Run a Gmail API request, translating HttpError into GmailError."""
    try:
        return fn()
    except HttpError as exc:
        status = getattr(exc.resp, "status", 502)
        reason = getattr(exc, "reason", None) or str(exc)
        if status == 401:
            raise GmailAuthError() from exc
        if status == 403:
            raise GmailError(f"Gmail refused the request: {reason}", 403) from exc
        if status == 404:
            raise GmailError("Message not found.", 404) from exc
        raise GmailError(f"Gmail API error: {reason}", 502) from exc
    except OSError as exc:
        raise GmailError("Could not reach the Gmail API.", 502) from exc


def get_profile_email(creds: Credentials) -> str:
    """Return the connected mailbox address."""
    return _call(lambda: _service(creds).users().getProfile(userId="me").execute()).get("emailAddress", "")


def _headers(payload: dict) -> dict[str, str]:
    return {h["name"].lower(): h["value"] for h in payload.get("headers", [])}


def _iso_date(message: dict) -> str | None:
    ms = message.get("internalDate")
    if ms:
        return datetime.fromtimestamp(int(ms) / 1000, tz=timezone.utc).isoformat().replace("+00:00", "Z")
    return None


def list_messages(creds: Credentials, max_results: int, query: str) -> list[dict[str, str | None]]:
    """List message metadata (from, subject, snippet, date, id) using one batched request."""
    svc = _service(creds)
    resp = _call(lambda: svc.users().messages().list(userId="me", maxResults=max_results, q=query).execute())
    ids = [m["id"] for m in resp.get("messages", [])]
    found: dict[str, dict] = {}

    def on_item(_req_id: str, response: dict | None, exc: Exception | None) -> None:
        if exc is None and response:
            found[response["id"]] = response

    if ids:
        batch = svc.new_batch_http_request(callback=on_item)
        for mid in ids:
            batch.add(
                svc.users().messages().get(userId="me", id=mid, format="metadata", metadataHeaders=["From", "Subject", "Date"])
            )
        _call(batch.execute)

    out = []
    for mid in ids:
        msg = found.get(mid)
        if not msg:
            continue
        h = _headers(msg.get("payload", {}))
        out.append(
            {
                "id": mid,
                "sender": h.get("from", ""),
                "subject": h.get("subject", "(no subject)"),
                "snippet": html.unescape(msg.get("snippet", "")),
                "date": _iso_date(msg) or h.get("date"),
            }
        )
    return out


def _b64(data: str) -> str:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", errors="replace")


def _collect(part: dict, plain: list[str], markup: list[str], depth: int = 0) -> None:
    if depth > 12:
        return
    mime = part.get("mimeType", "")
    data = part.get("body", {}).get("data")
    if data and mime == "text/plain":
        plain.append(_b64(data))
    elif data and mime == "text/html":
        markup.append(_b64(data))
    for sub in part.get("parts", []) or []:
        _collect(sub, plain, markup, depth + 1)


def _strip_html(raw: str) -> str:
    raw = re.sub(r"(?is)<(script|style).*?</\1>", " ", raw)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"(?s)<[^>]+>", " ", raw))).strip()


def get_message(creds: Credentials, message_id: str) -> dict[str, str]:
    """Fetch one message and return sender, subject, snippet and ``text`` ("Subject: ..." + body)."""
    msg = _call(lambda: _service(creds).users().messages().get(userId="me", id=message_id, format="full").execute())
    payload = msg.get("payload", {})
    h = _headers(payload)
    plain: list[str] = []
    markup: list[str] = []
    _collect(payload, plain, markup)
    body = "\n".join(p for p in plain if p.strip()) or " ".join(_strip_html(m) for m in markup)
    subject = h.get("subject", "")
    snippet = html.unescape(msg.get("snippet", ""))
    text = f"Subject: {subject}\n\n{body or snippet}"[:MAX_BODY_CHARS]
    return {"sender": h.get("from", ""), "subject": subject or "(no subject)", "snippet": snippet, "text": text}


def move_to_spam(creds: Credentials, message_ids: list[str]) -> None:
    """Add the SPAM label (and drop INBOX) for the given messages. Needs gmail.modify."""
    body = {"ids": message_ids, "addLabelIds": ["SPAM"], "removeLabelIds": ["INBOX"]}
    _call(lambda: _service(creds).users().messages().batchModify(userId="me", body=body).execute())
