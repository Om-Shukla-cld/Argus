from datetime import datetime

from app.scoring import rule_based_score, compute_fraud_score


def test_high_amount_deviation_flagged():
    score, reasons = rule_based_score(
        amount=10000, avg_amount=500, merchant_category="retail",
        location="Mumbai,IN", velocity_flag=None, geo_flag=None,
    )
    assert score >= 30
    assert any("average" in r for r in reasons)


def test_velocity_flag_adds_score():
    score, reasons = rule_based_score(
        amount=100, avg_amount=100, merchant_category="retail",
        location="Delhi,IN", velocity_flag="HIGH_VELOCITY", geo_flag=None,
    )
    assert score >= 25
    assert any("velocity" in r.lower() for r in reasons)


def test_geo_jump_flag_is_high_weight():
    score, reasons = rule_based_score(
        amount=100, avg_amount=100, merchant_category="retail",
        location="Tokyo,JP", velocity_flag=None, geo_flag="IMPOSSIBLE_TRAVEL",
    )
    assert score >= 35
    assert any("travel" in r.lower() for r in reasons)


def test_normal_transaction_low_score():
    score, reasons = compute_fraud_score(
        amount=250, avg_amount=300, merchant_category="grocery",
        location="Lucknow,IN", velocity_flag=None, geo_flag=None,
        timestamp=datetime(2026, 8, 23, 14, 0),
    )
    assert score < 50


def test_combined_flags_push_score_high():
    score, reasons = compute_fraud_score(
        amount=15000, avg_amount=500, merchant_category="crypto",
        location="unknown", velocity_flag="HIGH_VELOCITY", geo_flag="IMPOSSIBLE_TRAVEL",
        timestamp=datetime(2026, 8, 23, 3, 0),
    )
    assert score >= 70
