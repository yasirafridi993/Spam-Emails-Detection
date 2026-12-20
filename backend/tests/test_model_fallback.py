"""Fallback path: a bad/mismatched/missing pickle triggers retraining from the CSV."""
from __future__ import annotations

import pickle
import warnings
from pathlib import Path

from sklearn.exceptions import InconsistentVersionWarning

from app import model


def _paths(tmp_path: Path, tmp_dir: Path):
    return tmp_path / "m.pkl", tmp_dir / "emails.csv"


def test_corrupt_pickle_triggers_retrain(tmp_path, tmp_dir):
    model_path, dataset = _paths(tmp_path, tmp_dir)
    model_path.write_bytes(b"this is not a pickle")
    pipe = model.load_model(model_path, dataset)
    assert pipe is not None
    assert model.model_info()["source"] == "retrained"
    assert model.model_info()["fallback_reason"]
    # The replacement pickle is valid and predictions work.
    assert hasattr(pickle.loads(model_path.read_bytes()), "predict")
    assert model.predict("Subject: win free money now click here to claim your prize")["label"] == "spam"


def test_missing_pickle_triggers_retrain(tmp_path, tmp_dir):
    model_path, dataset = _paths(tmp_path, tmp_dir)
    assert not model_path.exists()
    model.load_model(model_path, dataset)
    assert model_path.exists()
    assert model.model_info()["source"] == "retrained"


def test_version_mismatch_triggers_retrain(tmp_path, tmp_dir, monkeypatch):
    model_path, dataset = _paths(tmp_path, tmp_dir)
    model.load_model(model_path, dataset)  # create a valid pickle first
    real_load = pickle.load

    def noisy_load(fh):
        warnings.warn(InconsistentVersionWarning(estimator_name="Pipeline", current_sklearn_version="9.9", original_sklearn_version="0.1"))
        return real_load(fh)

    monkeypatch.setattr(model.pickle, "load", noisy_load)
    model.load_model(model_path, dataset)
    info = model.model_info()
    assert info["source"] == "retrained" and "mismatch" in info["fallback_reason"]


def test_valid_pickle_is_loaded_without_retrain(tmp_path, tmp_dir):
    model_path, dataset = _paths(tmp_path, tmp_dir)
    model.load_model(model_path, dataset)  # trains + saves
    model.load_model(model_path, dataset)  # now loads the file
    assert model.model_info()["source"] == "file"


def test_short_text_is_graceful():
    r = model.predict("hi")
    assert r["label"] == "ham" and r["confidence"] == 0.0 and r["note"]
    assert model.predict("")["label"] == "ham"
