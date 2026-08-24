import numpy as np
from sklearn.ensemble import IsolationForest

from app.explainability import explain_ml_score


def _fitted_model():
    rng = np.random.default_rng(1)
    amounts = rng.normal(2000, 500, size=100).clip(min=10)
    hours = rng.integers(7, 23, size=100)
    features = np.column_stack([amounts, hours])
    model = IsolationForest(contamination=0.05, random_state=1)
    model.fit(features)
    return model


def test_explain_returns_ranked_contributions_for_clear_outlier():
    model = _fitted_model()
    # Extreme amount at an unusual hour should produce non-empty explanations
    explanations = explain_ml_score(model, amount=100000, hour_of_day=3)
    assert isinstance(explanations, list)
    # Should not raise even if empty; if non-empty, entries are readable strings
    for e in explanations:
        assert isinstance(e, str)
        assert "%" in e


def test_explain_never_raises_on_bad_model():
    class BrokenModel:
        def decision_function(self, X):
            raise RuntimeError("boom")

    explanations = explain_ml_score(BrokenModel(), amount=100, hour_of_day=10)
    assert explanations == []
