"""Retrain the spam model from the CSV dataset.

Usage (from ``backend/``)::

    python train.py [--dataset data/emails.csv] [--output models/model.pkl]
"""
from __future__ import annotations

import argparse
import logging
from pathlib import Path

from app.config import Settings, get_settings
from app.model import train_from_csv


def main() -> None:
    """Load CSV, clean text, train, print metrics and save the pickle."""
    settings = get_settings()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", default=str(settings.dataset_file))
    parser.add_argument("--output", default=str(settings.model_file))
    parser.add_argument("--test-size", type=float, default=0.2)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    dataset, output = Settings.resolve_path(args.dataset), Settings.resolve_path(args.output)
    _, m = train_from_csv(dataset, output, test_size=args.test_size)
    if m:
        tn, fp = m["confusion_matrix"][0]
        fn, tp = m["confusion_matrix"][1]
        print(f"Train / test size : {m['n_train']} / {m['n_test']}")
        print(f"Accuracy          : {m['accuracy']:.4f}")
        print(f"Precision         : {m['precision']:.4f}")
        print(f"Recall            : {m['recall']:.4f}")
        print(f"F1                : {m['f1']:.4f}")
        print("Confusion matrix  :")
        print("                 pred ham  pred spam")
        print(f"  actual ham     {tn:>8}  {fp:>9}")
        print(f"  actual spam    {fn:>8}  {tp:>9}")
    else:
        print("Dataset too small for a hold-out evaluation; metrics skipped.")
    print(f"Saved model to {output}")


if __name__ == "__main__":
    main()
