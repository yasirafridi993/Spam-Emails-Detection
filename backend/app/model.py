"""Model loading, retraining and prediction.

The pipeline is loaded once into a module-level singleton. If the pickle is missing,
corrupt, or was written by a different scikit-learn version, the model is retrained
from the CSV dataset and the new pickle replaces the old one.

Security note: ``pickle`` is only ever used on the locally configured MODEL_PATH
that this application (or its operator) wrote. Never point it at untrusted files.
"""
from __future__ import annotations

import logging
import math
import os
import pickle
import re
import tempfile
import threading
import warnings
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, TypedDict

import pandas as pd
import sklearn
from sklearn.exceptions import InconsistentVersionWarning
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_score, recall_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline

from .config import get_settings

logger = logging.getLogger("spamguard.model")

MIN_CLEAN_CHARS = 3
_NON_ALPHA = re.compile(r"[^a-z\s]")
_WHITESPACE = re.compile(r"\s+")

_lock = threading.RLock()
_pipeline: Pipeline | None = None
_meta: dict[str, Any] = {}


class ModelLoadError(RuntimeError):
    """Raised when a model pickle cannot be trusted or used."""


class PredictionResult(TypedDict, total=False):
    """Result of :func:`predict`."""

    label: str
    confidence: float
    spam_probability: float
    note: str


def clean_text(text: str) -> str:
    """Normalise text exactly like the training notebook: lowercase, letters only, single spaces."""
    lowered = str(text).lower()
    return _WHITESPACE.sub(" ", _NON_ALPHA.sub(" ", lowered)).strip()


def build_pipeline() -> Pipeline:
    """Create an untrained TF-IDF + logistic regression pipeline."""
    return Pipeline(
        [
            ("vectorizer", TfidfVectorizer(ngram_range=(1, 2), max_features=50000, stop_words="english")),
            ("classifier", LogisticRegression(max_iter=1000)),
        ]
    )


def load_dataset(path: Path) -> pd.DataFrame:
    """Load and clean the training CSV (columns ``text`` and ``spam``)."""
    if not path.exists():
        raise FileNotFoundError(f"Dataset not found: {path}")
    df = pd.read_csv(path)
    missing = {"text", "spam"} - set(df.columns)
    if missing:
        raise ValueError(f"Dataset is missing column(s): {', '.join(sorted(missing))}")
    df = df.dropna(subset=["text", "spam"]).copy()
    df["text"] = df["text"].astype(str).map(clean_text)
    df["spam"] = df["spam"].astype(int)
    df = df[df["text"].str.len() > 0].drop_duplicates(subset=["text"])
    return df.reset_index(drop=True)


def _save_pickle(pipeline: Pipeline, path: Path) -> None:
    """Write the pipeline atomically."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            pickle.dump(pipeline, fh)
        os.replace(tmp, path)
    except Exception:
        Path(tmp).unlink(missing_ok=True)
        raise


def train_from_csv(
    dataset_path: Path,
    model_path: Path,
    *,
    evaluate: bool = True,
    test_size: float = 0.2,
    seed: int = 42,
) -> tuple[Pipeline, dict[str, Any] | None]:
    """Train on the CSV, optionally evaluate on a hold-out split, refit on all data and save.

    Returns the fitted pipeline and a metrics dict (or ``None`` if evaluation was skipped).
    """
    df = load_dataset(dataset_path)
    if df["spam"].nunique() < 2:
        raise ValueError("Dataset must contain both spam and ham examples.")

    metrics: dict[str, Any] | None = None
    if evaluate and df["spam"].value_counts().min() >= 5:
        x_train, x_test, y_train, y_test = train_test_split(
            df["text"], df["spam"], test_size=test_size, random_state=seed, stratify=df["spam"]
        )
        probe = build_pipeline().fit(x_train, y_train)
        pred = probe.predict(x_test)
        metrics = {
            "accuracy": float(accuracy_score(y_test, pred)),
            "precision": float(precision_score(y_test, pred, zero_division=0)),
            "recall": float(recall_score(y_test, pred, zero_division=0)),
            "f1": float(f1_score(y_test, pred, zero_division=0)),
            "confusion_matrix": confusion_matrix(y_test, pred, labels=[0, 1]).tolist(),
            "n_train": int(len(x_train)),
            "n_test": int(len(x_test)),
        }

    pipeline = build_pipeline().fit(df["text"], df["spam"])
    _save_pickle(pipeline, model_path)
    logger.info("Trained model on %d emails and saved to %s", len(df), model_path)
    return pipeline, metrics


def _spam_probability(pipeline: Any, cleaned: str) -> float:
    """Probability that ``cleaned`` is spam, via predict_proba, decision_function+sigmoid, or predict."""
    if hasattr(pipeline, "predict_proba"):
        proba = pipeline.predict_proba([cleaned])[0]
        classes = list(getattr(pipeline, "classes_", [0, 1]))
        idx = len(proba) - 1
        for key in (1, True, "spam"):
            if key in classes:
                idx = classes.index(key)
                break
        return float(proba[idx])
    if hasattr(pipeline, "decision_function"):
        z = max(-500.0, min(500.0, float(pipeline.decision_function([cleaned])[0])))
        return 1.0 / (1.0 + math.exp(-z))
    return 1.0 if pipeline.predict([cleaned])[0] in (1, True, "spam") else 0.0


def _read_pickle(path: Path) -> Pipeline:
    """Unpickle the model, rejecting version-mismatched or non-functional objects."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with open(path, "rb") as fh:
            obj = pickle.load(fh)  # noqa: S301 - trusted, locally configured artifact
    mismatch = [w for w in caught if issubclass(w.category, InconsistentVersionWarning)]
    if mismatch:
        raise ModelLoadError(f"scikit-learn version mismatch: {mismatch[0].message}")
    if not hasattr(obj, "predict"):
        raise ModelLoadError(f"Pickle does not contain an estimator (got {type(obj).__name__}).")
    _spam_probability(obj, "smoke test email")  # fails fast if the object is unusable
    return obj


def load_model(model_path: Path | None = None, dataset_path: Path | None = None) -> Pipeline:
    """Load the pickle into the module singleton, retraining from CSV on any failure."""
    global _pipeline, _meta
    settings = get_settings()
    model_path = Path(model_path) if model_path else settings.model_file
    dataset_path = Path(dataset_path) if dataset_path else settings.dataset_file

    with _lock:
        reason: str | None = None
        pipeline: Pipeline | None = None
        metrics: dict[str, Any] | None = None
        try:
            pipeline = _read_pickle(model_path)
            source = "file"
            logger.info("Loaded model from %s", model_path)
        except FileNotFoundError:
            reason = f"Model file not found at {model_path}"
        except Exception as exc:  # noqa: BLE001 - any failure triggers the fallback
            reason = f"{type(exc).__name__}: {exc}"

        if pipeline is None:
            logger.error("Could not load model (%s). Retraining from %s (scikit-learn %s).", reason, dataset_path, sklearn.__version__)
            pipeline, metrics = train_from_csv(dataset_path, model_path)
            source = "retrained"

        _pipeline = pipeline
        _meta = {
            "path": str(model_path),
            "dataset_path": str(dataset_path),
            "source": source,
            "fallback_reason": reason,
            "loaded_at": datetime.now(timezone.utc).isoformat(),
            "metrics": metrics,
        }
        return pipeline


def retrain() -> dict[str, Any]:
    """Retrain from the configured dataset, replace the singleton and return metrics."""
    global _pipeline, _meta
    settings = get_settings()
    with _lock:
        pipeline, metrics = train_from_csv(settings.dataset_file, settings.model_file)
        _pipeline = pipeline
        _meta = {
            "path": str(settings.model_file),
            "dataset_path": str(settings.dataset_file),
            "source": "retrained",
            "fallback_reason": "Manual retrain",
            "loaded_at": datetime.now(timezone.utc).isoformat(),
            "metrics": metrics,
        }
    return {"metrics": metrics, "info": model_info()}


def get_model() -> Pipeline:
    """Return the singleton pipeline, loading it on first use."""
    with _lock:
        if _pipeline is None:
            return load_model()
        return _pipeline


def model_name() -> str:
    """Human-readable ``Vectorizer + Classifier`` name."""
    steps = getattr(get_model(), "steps", None)
    if steps:
        return " + ".join(type(step).__name__ for _, step in steps)
    return type(get_model()).__name__


def predict(text: str) -> PredictionResult:
    """Classify one email. Empty or very short text returns ``ham`` with zero confidence."""
    cleaned = clean_text(text or "")
    if len(cleaned) < MIN_CLEAN_CHARS:
        return {
            "label": "ham",
            "confidence": 0.0,
            "spam_probability": 0.0,
            "note": "Text is too short to classify reliably.",
        }
    p = min(1.0, max(0.0, _spam_probability(get_model(), cleaned)))
    return {
        "label": "spam" if p >= 0.5 else "ham",
        "confidence": round(max(p, 1.0 - p), 6),
        "spam_probability": round(p, 6),
    }


def model_info() -> dict[str, Any]:
    """Describe the loaded model for the Settings page."""
    pipeline = get_model()
    steps = getattr(pipeline, "steps", [])
    path = Path(_meta.get("path", get_settings().model_file))
    return {
        "loaded_path": str(path),
        "name": model_name(),
        "vectorizer": type(steps[0][1]).__name__ if steps else None,
        "classifier": type(steps[-1][1]).__name__ if steps else type(pipeline).__name__,
        "sklearn_version": sklearn.__version__,
        "source": _meta.get("source"),
        "fallback_reason": _meta.get("fallback_reason"),
        "loaded_at": _meta.get("loaded_at"),
        "file_size_bytes": path.stat().st_size if path.exists() else None,
        "metrics": _meta.get("metrics"),
    }
