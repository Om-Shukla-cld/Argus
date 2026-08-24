"""
Explains *why* the IsolationForest gave a transaction the anomaly score it
did, using SHAP.

Without this, a flagged transaction only shows a number
("ML anomaly score = 78") which is not something a compliance/audit team
can act on or defend to a regulator. This module attributes that score to
the individual input features (amount, hour_of_day) so the alert reason
can say *which* feature drove the anomaly, and by how much.

IsolationForest doesn't have a native tree-structure SHAP explainer the
way e.g. XGBoost does, so we wrap `decision_function` in a general
`shap.Explainer`, which picks an appropriate model-agnostic algorithm
(permutation-based) against a small background sample. This is
approximate but is the standard way to get feature attributions out of
an IsolationForest.
"""
import logging

import numpy as np
import shap

logger = logging.getLogger(__name__)

FEATURE_NAMES = ["amount", "hour_of_day"]

# Cached per-process; built lazily against whatever model is currently
# loaded in app.scoring, and rebuilt if that model object changes (e.g.
# after a retrain triggers a fresh import in a new worker process).
_explainer_cache: dict = {}


def _background_sample() -> np.ndarray:
    """A small representative sample of 'typical' feature values, used as
    SHAP's reference point for what 'normal' looks like."""
    rng = np.random.default_rng(7)
    amounts = rng.normal(loc=2000, scale=800, size=50).clip(min=10)
    hours = rng.integers(7, 23, size=50)
    return np.column_stack([amounts, hours])


def _get_explainer(model):
    cache_key = id(model)
    if cache_key not in _explainer_cache:
        background = _background_sample()
        _explainer_cache.clear()  # only ever cache the current process's live model
        _explainer_cache[cache_key] = shap.Explainer(
            model.decision_function, background, algorithm="permutation"
        )
    return _explainer_cache[cache_key]


def explain_ml_score(model, amount: float, hour_of_day: int) -> list[str]:
    """
    Returns human-readable, ranked explanation strings, e.g.:
    ["amount contributed most to the anomaly score (63%)",
     "hour_of_day contributed the rest (37%)"]
    Falls back to an empty list (never raises) — explainability is a nice
    to have on top of the score, not a dependency the scoring pipeline
    should ever fail because of.
    """
    try:
        explainer = _get_explainer(model)
        features = np.array([[amount, hour_of_day]])
        shap_values = explainer(features, max_evals=200)
        contributions = np.abs(shap_values.values[0])
        total = contributions.sum()
        if total <= 0:
            return []

        ranked = sorted(
            zip(FEATURE_NAMES, contributions), key=lambda x: x[1], reverse=True
        )
        explanations = []
        for name, value in ranked:
            pct = round(100 * value / total)
            if pct <= 0:
                continue
            label = "amount" if name == "amount" else "time of day"
            explanations.append(f"{label} contributed {pct}% of the anomaly signal")
        return explanations
    except Exception:
        logger.exception("SHAP explanation failed, continuing without it")
        return []
