"""GET /stats, GET /history and POST /history/{id}/rerun."""
from __future__ import annotations

import math
import re
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from .. import model
from ..db import Email, Prediction, Scan, create_scan, get_db, iso, save_prediction, utcnow
from ..schemas import HistoryItem, HistoryPage, OverTimePoint, PredictResponse, StatsResponse
from .predict import classify

router = APIRouter(tags=["stats"])


@router.get("/stats", response_model=StatsResponse)
def stats(days: int = Query(30, ge=1, le=365), db: Session = Depends(get_db)) -> StatsResponse:
    """Totals, rates, average confidence and per-day detections for the dashboard."""
    spam_case = case((Prediction.label == "spam", 1), else_=0)
    total, spam, avg_conf = db.execute(
        select(func.count(Prediction.id), func.coalesce(func.sum(spam_case), 0), func.coalesce(func.avg(Prediction.confidence), 0.0))
    ).one()
    ham = total - spam

    since = utcnow() - timedelta(days=days)
    day = func.date(Prediction.created_at)
    rows = db.execute(
        select(day, func.sum(spam_case), func.count(Prediction.id))
        .where(Prediction.created_at >= since)
        .group_by(day)
        .order_by(day)
    ).all()
    over_time = [OverTimePoint(date=str(d), spam=int(s or 0), ham=int(c) - int(s or 0)) for d, s, c in rows]

    return StatsResponse(
        total_scanned=int(total),
        spam_detected=int(spam),
        ham_detected=int(ham),
        spam_rate=round(spam / total, 4) if total else 0.0,
        ham_rate=round(ham / total, 4) if total else 0.0,
        avg_confidence=round(float(avg_conf), 4),
        over_time=over_time,
    )


@router.get("/history", response_model=HistoryPage)
def history(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    q: str = Query("", max_length=200),
    db: Session = Depends(get_db),
) -> HistoryPage:
    """Paginated past predictions, newest first, with optional text search."""
    stmt = select(Prediction, Email, Scan).join(Email, Email.id == Prediction.email_id).join(Scan, Scan.id == Email.scan_id)
    q = q.strip()
    if q:
        stmt = stmt.where(
            or_(
                Email.subject.icontains(q, autoescape=True),
                Email.sender.icontains(q, autoescape=True),
                Email.snippet.icontains(q, autoescape=True),
                Email.text.icontains(q, autoescape=True),
            )
        )
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.execute(stmt.order_by(Prediction.id.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    items = [
        HistoryItem(
            id=pred.id,
            created_at=iso(pred.created_at) or "",
            source=scan.source,
            sender=email.sender,
            subject=email.subject,
            preview=re.sub(r"\s+", " ", email.text[:300]).strip(),
            label=pred.label,
            confidence=pred.confidence,
            spam_probability=pred.spam_probability,
            gmail_message_id=email.gmail_message_id,
        )
        for pred, email, scan in rows
    ]
    return HistoryPage(items=items, total=total, page=page, page_size=page_size, pages=max(1, math.ceil(total / page_size)))


@router.post("/history/{prediction_id}/rerun", response_model=PredictResponse)
def rerun(prediction_id: int, db: Session = Depends(get_db)) -> PredictResponse:
    """Classify a stored email again with the current model and record the new prediction."""
    original = db.execute(
        select(Email).join(Prediction, Prediction.email_id == Email.id).where(Prediction.id == prediction_id)
    ).scalar_one_or_none()
    if original is None:
        raise HTTPException(status_code=404, detail="History entry not found.")
    result, latency = classify(original.text)
    name = model.model_name()
    scan = create_scan(db, "rerun")
    save_prediction(
        db,
        scan_id=scan.id,
        text=original.text,
        result=result,
        model_name=name,
        latency_ms=latency,
        sender=original.sender,
        subject=original.subject,
        snippet=original.snippet,
        gmail_message_id=original.gmail_message_id,
    )
    db.commit()
    return PredictResponse(
        label=result["label"],
        confidence=result["confidence"],
        spam_probability=result["spam_probability"],
        model=name,
        latency_ms=latency,
        note=result.get("note"),
    )
