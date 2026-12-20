"""Settings page endpoints: model info, masked env status, manual retrain."""
from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException

from .. import model
from ..config import get_settings
from ..schemas import ModelInfo, RetrainResponse, SettingsInfo

router = APIRouter(prefix="/settings", tags=["settings"])
logger = logging.getLogger("spamguard.settings")


@router.get("/info", response_model=SettingsInfo)
def info() -> SettingsInfo:
    """Model details and which environment variables are set (never their values)."""
    s = get_settings()
    return SettingsInfo(
        model=ModelInfo(**model.model_info()),
        env=s.env_status(),
        gmail_configured=s.gmail_configured,
        labeling_enabled=s.enable_gmail_labeling,
    )


@router.post("/retrain", response_model=RetrainResponse)
def retrain() -> RetrainResponse:
    """Retrain from the CSV dataset and hot-swap the loaded model."""
    try:
        out = model.retrain()
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    logger.info("Model retrained via API")
    return RetrainResponse(metrics=out["metrics"], info=ModelInfo(**out["info"]))
