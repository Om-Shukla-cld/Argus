import uuid

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import pytest

from app.database import Base
from app.models import TrainingLabel
from app import retrain


def _uuid():
    return str(uuid.uuid4())


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()


def test_skips_retrain_below_min_labels(db_session, monkeypatch):
    monkeypatch.setattr(retrain.settings, "retrain_min_new_labels", 20)
    for i in range(5):
        db_session.add(TrainingLabel(
            transaction_id=_uuid(), amount=100.0, hour_of_day=12, label="false_positive"
        ))
    db_session.commit()

    result = retrain.retrain_if_ready(db_session)
    assert result is None


def test_retrains_when_enough_labels(db_session, monkeypatch, tmp_path):
    monkeypatch.setattr(retrain.settings, "retrain_min_new_labels", 3)
    monkeypatch.setattr(retrain.settings, "model_dir", str(tmp_path))

    for i in range(5):
        db_session.add(TrainingLabel(
            transaction_id=_uuid(), amount=500.0 + i, hour_of_day=10,
            label="false_positive" if i % 2 == 0 else "confirmed_fraud",
        ))
    db_session.commit()

    result = retrain.retrain_if_ready(db_session)
    assert result is not None
    assert result["false_positive_labels_folded_in"] == 3
    assert result["confirmed_fraud_labels_seen"] == 2
    assert (tmp_path / "isolation_forest.joblib").exists()


def test_force_retrain_ignores_min_threshold(db_session, monkeypatch, tmp_path):
    monkeypatch.setattr(retrain.settings, "retrain_min_new_labels", 999)
    monkeypatch.setattr(retrain.settings, "model_dir", str(tmp_path))

    result = retrain.retrain_if_ready(db_session, force=True)
    assert result is not None
    assert (tmp_path / "isolation_forest.joblib").exists()
