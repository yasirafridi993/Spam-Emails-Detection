"""API tests for /predict, /predict/batch, /stats, /history and error handling."""
from __future__ import annotations

SPAM_TEXT = "Subject: win free money now click here to claim your prize"
HAM_TEXT = "Subject: meeting tomorrow at ten please review the project schedule"


def test_predict_spam(client):
    r = client.post("/predict", json={"text": SPAM_TEXT})
    assert r.status_code == 200
    body = r.json()
    assert body["label"] == "spam"
    assert 0.5 <= body["confidence"] <= 1.0
    assert body["spam_probability"] > 0.5
    assert body["latency_ms"] >= 0
    assert "LogisticRegression" in body["model"]


def test_predict_ham(client):
    body = client.post("/predict", json={"text": HAM_TEXT}).json()
    assert body["label"] == "ham"
    assert body["spam_probability"] < 0.5


def test_predict_rejects_blank_and_missing(client):
    r = client.post("/predict", json={"text": "   "})
    assert r.status_code == 422 and "error" in r.json()
    assert client.post("/predict", json={}).status_code == 422


def test_batch_keeps_order_and_handles_short_text(client):
    r = client.post("/predict/batch", json={"texts": [SPAM_TEXT, "", HAM_TEXT]})
    assert r.status_code == 200
    labels = [x["label"] for x in r.json()["results"]]
    assert labels == ["spam", "ham", "ham"]
    assert r.json()["results"][1]["note"]


def test_stats_and_history_reflect_predictions(client):
    client.post("/predict", json={"text": SPAM_TEXT})
    stats = client.get("/stats").json()
    assert stats["total_scanned"] >= 1
    assert stats["spam_detected"] + stats["ham_detected"] == stats["total_scanned"]
    assert stats["over_time"]

    page = client.get("/history", params={"q": "prize", "page_size": 5}).json()
    assert page["total"] >= 1
    first = page["items"][0]
    rerun = client.post(f"/history/{first['id']}/rerun")
    assert rerun.status_code == 200 and rerun.json()["label"] == "spam"
    assert client.post("/history/999999/rerun").status_code == 404


def test_gmail_status_not_connected_and_protected(client):
    s = client.get("/gmail/status").json()
    assert s["connected"] is False and s["configured"] is False
    assert client.get("/gmail/messages").status_code == 401
    assert client.get("/gmail/auth-url").status_code == 503


<<<<<<< HEAD
def test_gmail_status_recovers_when_browser_session_cookie_changes(client):
    from app.db import GmailAccount, SessionLocal

    db = SessionLocal()
    account = GmailAccount(
        session_id="A" * 32,
        email="saved@example.com",
        token_encrypted="not-used-by-status",
        scopes="https://www.googleapis.com/auth/gmail.readonly",
    )
    db.add(account)
    db.commit()
    db.close()

    try:
        status = client.get("/gmail/status").json()
        assert status["connected"] is True
        assert status["email"] == "saved@example.com"
    finally:
        db = SessionLocal()
        db.query(GmailAccount).filter(GmailAccount.session_id == "A" * 32).delete()
=======
def test_single_gmail_account_survives_different_local_session_ids():
    from app.db import GmailAccount, SessionLocal
    from app.gmail_service import get_account

    db = SessionLocal()
    try:
        db.query(GmailAccount).delete()
        db.add(
            GmailAccount(
                session_id="existing-session",
                email="user@example.com",
                token_encrypted="encrypted",
                scopes="https://www.googleapis.com/auth/gmail.readonly",
            )
        )
        db.commit()
        assert get_account(db, "new-browser-session").email == "user@example.com"
    finally:
        db.query(GmailAccount).delete()
>>>>>>> 3d0616339118e7ff13562fdc80f79db4526fc7d6
        db.commit()
        db.close()


def test_settings_info_masks_values(client):
    body = client.get("/settings/info").json()
    assert body["model"]["classifier"] == "LogisticRegression"
    assert all(isinstance(v, bool) for v in body["env"].values())


def test_frontend_is_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "<main" in r.text
    assert client.get("/static/js/app.js").status_code == 200
    assert client.get("/nope").json()["error"]
