"""
Retrains the IsolationForest anomaly model using analyst feedback instead
of the frozen synthetic dataset it ships with.

Closing the loop:
  1. An analyst resolves an alert as confirmed_fraud / false_positive
     (POST /alerts/{id}/resolve) -> app.crud.resolve_alert writes a
     TrainingLabel row with the transaction's (amount, hour_of_day, label).
  2. This module is run periodically (Celery beat, see app.celery_app) and
     pulls every TrainingLabel since the model's last training run.
  3. false_positive-labeled transactions are the most valuable signal here:
     they are, by definition, *normal* points that the current model got
     wrong. We fold them into the "normal" training set so the model
     stops flagging that pattern. confirmed_fraud labels are kept out of
     the "normal" fit (IsolationForest trains on what normal looks like)
     but are logged/counted for visibility into precision over time.
  4. If enough new labels have accumulated (settings.retrain_min_new_labels),
     refit and persist a new model via app.model_store.save_model.

This is intentionally simple (no train/test split, no hyperparameter
search) — the point is demonstrating the feedback loop end-to-end, not
building a production MLOps pipeline.
"""
import logging
from typing import Optional

import numpy as np
from sklearn.ensemble import IsolationForest
from sqlalchemy.orm import Session

from app.config import settings
from app.model_store import save_model, get_model_metadata
from app.models import TrainingLabel

logger = logging.getLogger(__name__)


def _synthetic_normal_features(n: int = 500) -> np.ndarray:
    """The same baseline synthetic data the bootstrap model uses, so a
    retrain doesn't throw away everything we knew before real feedback
    existed — it augments it."""
    rng = np.random.default_rng(42)
    amounts = rng.normal(loc=2000, scale=800, size=n).clip(min=10)
    hours = rng.integers(7, 23, size=n)
    return np.column_stack([amounts, hours])


def collect_training_features(db: Session) -> tuple[np.ndarray, int, int]:
    """
    Returns (feature_matrix, n_false_positive, n_confirmed_fraud) built
    from analyst-labeled transactions plus the synthetic baseline.
    """
    labels = db.query(TrainingLabel).all()

    normal_rows = list(_synthetic_normal_features())
    n_false_positive = 0
    n_confirmed_fraud = 0

    for label in labels:
        if label.label == "false_positive":
            # The model wrongly flagged this — it IS normal, teach it that.
            normal_rows.append([label.amount, label.hour_of_day])
            n_false_positive += 1
        elif label.label == "confirmed_fraud":
            n_confirmed_fraud += 1
            # Not added to the "normal" fit set on purpose.

    return np.array(normal_rows), n_false_positive, n_confirmed_fraud, len(labels)


def retrain_if_ready(db: Session, force: bool = False) -> Optional[dict]:
    """
    Checks whether enough new feedback has accumulated since the last
    training run and, if so, retrains + persists a new model.
    Returns a summary dict if a retrain happened, else None.
    """
    metadata = get_model_metadata()
    features, n_fp, n_fraud, n_total_labels = collect_training_features(db)

    if not force and n_total_labels < settings.retrain_min_new_labels:
        logger.info(
            "Skipping retrain: only %d labels so far (need %d)",
            n_total_labels, settings.retrain_min_new_labels,
        )
        return None

    model = IsolationForest(contamination=0.05, random_state=42)
    model.fit(features)
    save_model(model, trained_on_rows=len(features), source="retrain")

    summary = {
        "trained_on_rows": len(features),
        "false_positive_labels_folded_in": n_fp,
        "confirmed_fraud_labels_seen": n_fraud,
        "previous_source": metadata.get("source"),
    }
    logger.info("Model retrained: %s", summary)
    return summary
