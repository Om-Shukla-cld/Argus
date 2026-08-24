from datetime import datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.fraud_ring import detect_rings_for_attribute, detect_all_rings
from app.models import Transaction, User


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()


def _make_user(db, name):
    user = User(name=name, email=f"{name}@example.com", hashed_password="x")
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _make_txn(db, user, **kwargs):
    txn = Transaction(
        user_id=user.id,
        amount=kwargs.get("amount", 100.0),
        merchant="Test Store",
        card_last4=kwargs.get("card_last4"),
        device_id=kwargs.get("device_id"),
        ip_address=kwargs.get("ip_address"),
        timestamp=kwargs.get("timestamp", datetime.utcnow()),
    )
    db.add(txn)
    db.commit()
    return txn


def test_no_ring_when_no_shared_attributes(db_session):
    u1 = _make_user(db_session, "alice")
    u2 = _make_user(db_session, "bob")
    _make_txn(db_session, u1, card_last4="1111")
    _make_txn(db_session, u2, card_last4="2222")

    rings = detect_rings_for_attribute(db_session, "card_last4")
    assert rings == []


def test_ring_detected_for_shared_card_above_min_members(db_session):
    users = [_make_user(db_session, f"user{i}") for i in range(3)]
    for u in users:
        _make_txn(db_session, u, card_last4="9999")

    rings = detect_rings_for_attribute(db_session, "card_last4")
    assert len(rings) == 1
    ring = rings[0]
    assert ring["shared_value"] == "9999"
    assert set(ring["member_user_ids"]) == {u.id for u in users}
    assert ring["risk_score"] > 0


def test_ring_not_flagged_below_min_members(db_session):
    u1 = _make_user(db_session, "alice")
    u2 = _make_user(db_session, "bob")
    _make_txn(db_session, u1, device_id="dev-1")
    _make_txn(db_session, u2, device_id="dev-1")

    # default ring_min_members is 3; only 2 users share this device
    rings = detect_rings_for_attribute(db_session, "device_id")
    assert rings == []


def test_detect_all_rings_covers_every_attribute(db_session):
    users = [_make_user(db_session, f"u{i}") for i in range(3)]
    for u in users:
        _make_txn(db_session, u, ip_address="10.0.0.5")

    rings = detect_all_rings(db_session)
    assert any(r["shared_attribute"] == "ip_address" for r in rings)
