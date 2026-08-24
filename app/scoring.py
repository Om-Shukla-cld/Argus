"""
Fraud scoring logic: a blend of hand-written rules (fast, explainable,
easy to tune) plus an IsolationForest model over a few numeric features
(amount, hour-of-day) to catch anomalies rules won't cover. Both
contribute to a single 0-100 score.

The ML model is loaded via app.model_store (persisted to disk, not
re-fit at import time) so that app.retrain.py can replace it with a
version trained on real analyst feedback without a code deploy.
"""
from datetime import datetime
from typing import Optional

import numpy as np

from app.explainability import explain_ml_score
from app.model_store import load_model

HIGH_RISK_LOCATIONS = {"unknown", "anonymous_proxy", "sanctioned_region"}

# Loaded once per process (FastAPI worker / Celery worker). Each process
# picks up whatever the latest persisted model is at startup; a retrain
# takes effect for new processes without touching this scoring code.
_iso_forest = load_model()


def rule_based_score(
    amount: float,
    avg_amount: float,
    merchant_category: Optional[str],
    location: Optional[str],
    velocity_flag: Optional[str],
    geo_flag: Optional[str],
) -> tuple[int, list[str]]:
    score = 0
    reasons: list[str] = []

    if avg_amount > 0 and amount > avg_amount * 5:
        score += 30
        reasons.append(f"Amount {amount:.2f} is 5x+ user's recent average ({avg_amount:.2f})")

    if location and location.lower() in HIGH_RISK_LOCATIONS:
        score += 25
        reasons.append(f"High-risk location: {location}")

    if velocity_flag:
        score += 25
        reasons.append("High transaction velocity in short window")

    if geo_flag:
        score += 35
        reasons.append("Impossible travel between consecutive transactions")

    if merchant_category in {"gambling", "crypto", "cash_advance"}:
        score += 10
        reasons.append(f"Higher-risk merchant category: {merchant_category}")

    return score, reasons


def ml_anomaly_score(amount: float, timestamp: datetime) -> int:
    hour = timestamp.hour
    features = np.array([[amount, hour]])
    # decision_function: higher = more normal, lower/negative = more anomalous
    raw = _iso_forest.decision_function(features)[0]
    # squash into 0-100, inverted so higher = more anomalous
    anomaly_pct = max(0, min(100, int((0.5 - raw) * 100)))
    return anomaly_pct


def compute_fraud_score(
    amount: float,
    avg_amount: float,
    merchant_category: Optional[str],
    location: Optional[str],
    velocity_flag: Optional[str],
    geo_flag: Optional[str],
    timestamp: datetime,
    ring_flag: bool = False,
) -> tuple[int, list[str]]:
    rule_score, reasons = rule_based_score(
        amount, avg_amount, merchant_category, location, velocity_flag, geo_flag
    )
    ml_score = ml_anomaly_score(amount, timestamp)
    if ml_score > 60:
        reasons.append(f"ML anomaly model flagged unusual pattern (score={ml_score})")
        # SHAP explanation: which feature actually drove the ML score,
        # not just the score itself — makes the alert reason auditable.
        for explanation in explain_ml_score(_iso_forest, amount, timestamp.hour):
            reasons.append(f"  \u21b3 {explanation}")

    if ring_flag:
        rule_score += 20
        reasons.append("User linked to a shared card/device/IP cluster with other users (possible fraud ring)")

    # weighted blend: rules are more trusted/explainable, ML adds a softer signal
    final_score = int(min(100, rule_score * 0.7 + ml_score * 0.3))
    return final_score, reasons
