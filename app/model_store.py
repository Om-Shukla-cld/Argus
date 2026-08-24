"""
Loads/saves the anomaly model from disk so it can be replaced by the
retraining job (app/retrain.py) without a code deploy — the FastAPI
process and Celery workers just pick up the new file on next load.

In production this would point at S3 / a model registry instead of a
local path; kept as a local path here to stay dependency-light for the
take-home/demo setup (see docker-compose volume `model-data`).
"""
import logging
from pathlib import Path
from datetime import datetime

import joblib
import numpy as np
from sklearn.ensemble import IsolationForest

from app.config import settings

logger = logging.getLogger(__name__)

def _model_dir() -> Path:
    # Read settings.model_dir at call time (not import time) so tests can
    # monkeypatch it and so a changed env var takes effect on next call.
    return Path(settings.model_dir)


def _model_path() -> Path:
    return _model_dir() / "isolation_forest.joblib"


def _metadata_path() -> Path:
    return _model_dir() / "model_metadata.joblib"


def _bootstrap_model() -> IsolationForest:
    """
    Initial model, trained on synthetic 'normal' transaction patterns —
    same baseline the system ships with before any real feedback exists.
    """
    rng = np.random.default_rng(42)
    normal_amounts = rng.normal(loc=2000, scale=800, size=500).clip(min=10)
    normal_hours = rng.integers(7, 23, size=500)
    features = np.column_stack([normal_amounts, normal_hours])

    model = IsolationForest(contamination=0.05, random_state=42)
    model.fit(features)
    return model


def load_model() -> IsolationForest:
    """Load the current model from disk, bootstrapping + persisting one if none exists yet."""
    try:
        model_path = _model_path()
        if model_path.exists():
            return joblib.load(model_path)
    except Exception:
        logger.exception("Failed to load persisted model, falling back to bootstrap model")

    model = _bootstrap_model()
    try:
        save_model(model, trained_on_rows=500, source="bootstrap")
    except Exception:
        logger.exception("Could not persist bootstrap model (non-fatal, using in-memory copy)")
    return model


def save_model(model: IsolationForest, trained_on_rows: int, source: str) -> None:
    _model_dir().mkdir(parents=True, exist_ok=True)
    joblib.dump(model, _model_path())
    joblib.dump(
        {
            "trained_on_rows": trained_on_rows,
            "source": source,  # "bootstrap" or "retrain"
            "trained_at": datetime.utcnow().isoformat(),
        },
        _metadata_path(),
    )
    logger.info("Model saved (%s rows, source=%s)", trained_on_rows, source)


def get_model_metadata() -> dict:
    metadata_path = _metadata_path()
    if metadata_path.exists():
        return joblib.load(metadata_path)
    return {"trained_on_rows": 500, "source": "bootstrap", "trained_at": None}
