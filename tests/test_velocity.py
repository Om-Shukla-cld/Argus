import fakeredis
import pytest

from app import velocity


@pytest.fixture(autouse=True)
def patch_redis(monkeypatch):
    fake = fakeredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr(velocity, "redis_client", fake)
    yield fake


def test_velocity_under_threshold_returns_none():
    for _ in range(3):
        flag = velocity.check_velocity("user-1")
    assert flag is None


def test_velocity_over_threshold_flags():
    flag = None
    for _ in range(10):
        flag = velocity.check_velocity("user-2")
    assert flag == "HIGH_VELOCITY"


def test_geo_jump_detected_for_fast_location_change():
    velocity.check_geo_jump("user-3", "Mumbai,IN")
    flag = velocity.check_geo_jump("user-3", "Tokyo,JP")
    assert flag == "IMPOSSIBLE_TRAVEL"


def test_geo_jump_not_flagged_for_same_location():
    velocity.check_geo_jump("user-4", "Delhi,IN")
    flag = velocity.check_geo_jump("user-4", "Delhi,IN")
    assert flag is None


def test_recent_avg_amount_computed_correctly():
    velocity.record_amount("user-5", 100)
    velocity.record_amount("user-5", 200)
    velocity.record_amount("user-5", 300)
    avg = velocity.get_recent_avg_amount("user-5")
    assert avg == 200
