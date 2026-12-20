"""POST /predict and POST /predict/batch."""
from __future__ import annotations

from time import perf_counter

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import model
from ..db import create_scan, get_db, save_prediction
from ..schemas import BatchRequest, BatchResponse, PredictRequest, PredictResponse

router = APIRouter(tags=["predict"])


def classify(text: str) -> tuple[dict, float]:
    """Run the model and return ``(result, latency_ms)``."""
    start = perf_counter()
    result = model.predict(text)
    return dict(result), round((perf_counter() - start) * 1000, 2)


def _response(result: dict, latency_ms: float, name: str) -> PredictResponse:
    return PredictResponse(
        label=result["label"],
        confidence=result["confidence"],
        spam_probability=result["spam_probability"],
        model=name,
        latency_ms=latency_ms,
        note=result.get("note"),
    )


@router.post("/predict", response_model=PredictResponse)
def predict_one(body: PredictRequest, db: Session = Depends(get_db)) -> PredictResponse:
    """Classify a single email and record the prediction."""
    result, latency = classify(body.text)
    name = model.model_name()
    scan = create_scan(db, "test")
    save_prediction(db, scan_id=scan.id, text=body.text, result=result, model_name=name, latency_ms=latency)
    db.commit()
    return _response(result, latency, name)


@router.post("/predict/batch", response_model=BatchResponse)
def predict_batch(body: BatchRequest, db: Session = Depends(get_db)) -> BatchResponse:
    """Classify many emails in one request and record every prediction."""
    name = model.model_name()
    scan = create_scan(db, "batch")
    out: list[PredictResponse] = []
    for text in body.texts:
        result, latency = classify(text)
        save_prediction(db, scan_id=scan.id, text=text, result=result, model_name=name, latency_ms=latency)
        out.append(_response(result, latency, name))
    db.commit()
    return BatchResponse(results=out)
