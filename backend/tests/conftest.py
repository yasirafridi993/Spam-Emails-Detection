"""Test fixtures: isolated temp model, dataset and database (set before the app is imported)."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pandas as pd
import pytest

_TMP = Path(tempfile.mkdtemp(prefix="spamguard-tests-"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TMP / 'test.db').as_posix()}"
os.environ["MODEL_PATH"] = str(_TMP / "model.pkl")
os.environ["DATASET_PATH"] = str(_TMP / "emails.csv")
os.environ["SECRET_KEY"] = "test-secret"
os.environ["GOOGLE_CLIENT_ID"] = ""
os.environ["GOOGLE_CLIENT_SECRET"] = ""

SPAM = [
    "Subject: win free money now click here to claim your prize",
    "Subject: cheap viagra pills discount order today limited offer",
    "Subject: congratulations you won a lottery send bank details",
    "Subject: earn extra cash fast work from home guaranteed income",
    "Subject: urgent act now free gift card exclusive deal click link",
]
HAM = [
    "Subject: meeting tomorrow at ten please review the project schedule",
    "Subject: lunch plans with the team on friday at noon",
    "Subject: quarterly report attached for your review and comments",
    "Subject: can you send me the updated budget spreadsheet",
    "Subject: thanks for the help with the code review yesterday",
]


def write_dataset(path: Path) -> None:
    """Write a small synthetic dataset (varied enough to train on)."""
    rows = [(f"{t} variant {i}", 1) for i in range(5) for t in SPAM] + [(f"{t} variant {i}", 0) for i in range(5) for t in HAM]
    pd.DataFrame(rows, columns=["text", "spam"]).to_csv(path, index=False)


write_dataset(_TMP / "emails.csv")


@pytest.fixture(scope="session")
def tmp_dir() -> Path:
    """Directory holding the temp model/dataset/db."""
    return _TMP


@pytest.fixture(scope="session")
def client():
    """TestClient with lifespan so the model loads (trains from the temp dataset) at startup."""
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        yield c
