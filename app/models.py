import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    Column, String, Float, DateTime, Integer, Boolean, ForeignKey, Enum, Text
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.database import Base


def gen_uuid():
    return str(uuid.uuid4())


class TransactionStatus(str, enum.Enum):
    pending = "pending"
    approved = "approved"
    flagged = "flagged"
    blocked = "blocked"


class AlertVerdict(str, enum.Enum):
    pending = "pending"              # not yet reviewed by an analyst
    confirmed_fraud = "confirmed_fraud"
    false_positive = "false_positive"


class User(Base):
    __tablename__ = "users"

    id = Column(UUID(as_uuid=False), primary_key=True, default=gen_uuid)
    name = Column(String, nullable=False)
    email = Column(String, unique=True, nullable=False, index=True)
    hashed_password = Column(String, nullable=False)
    avg_transaction_amount = Column(Float, default=0.0)
    risk_profile = Column(String, default="normal")  # normal / watch / high_risk
    created_at = Column(DateTime, default=datetime.utcnow)

    transactions = relationship("Transaction", back_populates="user")


class Transaction(Base):
    __tablename__ = "transactions"

    id = Column(UUID(as_uuid=False), primary_key=True, default=gen_uuid)
    user_id = Column(UUID(as_uuid=False), ForeignKey("users.id"), nullable=False, index=True)
    amount = Column(Float, nullable=False)
    merchant = Column(String, nullable=False)
    merchant_category = Column(String, nullable=True)
    location = Column(String, nullable=True)  # e.g. "Mumbai,IN"
    card_last4 = Column(String, nullable=True)
    device_id = Column(String, nullable=True, index=True)
    ip_address = Column(String, nullable=True, index=True)
    status = Column(Enum(TransactionStatus), default=TransactionStatus.pending)
    fraud_score = Column(Float, default=0.0)
    flagged = Column(Boolean, default=False)
    ring_flag = Column(Boolean, default=False)  # linked to a shared card/device/IP cluster
    timestamp = Column(DateTime, default=datetime.utcnow, index=True)

    user = relationship("User", back_populates="transactions")
    alerts = relationship("FraudAlert", back_populates="transaction")


class FraudAlert(Base):
    __tablename__ = "fraud_alerts"

    id = Column(UUID(as_uuid=False), primary_key=True, default=gen_uuid)
    transaction_id = Column(UUID(as_uuid=False), ForeignKey("transactions.id"), nullable=False)
    reason = Column(Text, nullable=False)
    severity = Column(String, default="medium")  # low / medium / high
    resolved = Column(Boolean, default=False)
    resolution_note = Column(Text, nullable=True)
    # Structured analyst feedback label, used as ground truth for model
    # retraining (see app/retrain.py). "confirmed_fraud" / "false_positive".
    verdict = Column(String, default=AlertVerdict.pending.value)
    created_at = Column(DateTime, default=datetime.utcnow)

    transaction = relationship("Transaction", back_populates="alerts")


class FraudRing(Base):
    """
    A cluster of users linked by a shared identifier (card, device, or IP)
    who transacted close together in time. Persisted so the same ring can
    be looked up / escalated / dismissed by an analyst instead of being
    recomputed from scratch on every request.
    """
    __tablename__ = "fraud_rings"

    id = Column(UUID(as_uuid=False), primary_key=True, default=gen_uuid)
    shared_attribute = Column(String, nullable=False)  # "card_last4" / "device_id" / "ip_address"
    shared_value = Column(String, nullable=False, index=True)
    member_count = Column(Integer, default=0)
    risk_score = Column(Float, default=0.0)
    status = Column(String, default="open")  # open / escalated / dismissed
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    members = relationship("FraudRingMember", back_populates="ring")


class FraudRingMember(Base):
    __tablename__ = "fraud_ring_members"

    id = Column(UUID(as_uuid=False), primary_key=True, default=gen_uuid)
    ring_id = Column(UUID(as_uuid=False), ForeignKey("fraud_rings.id"), nullable=False)
    user_id = Column(UUID(as_uuid=False), ForeignKey("users.id"), nullable=False)
    transaction_id = Column(UUID(as_uuid=False), ForeignKey("transactions.id"), nullable=False)
    added_at = Column(DateTime, default=datetime.utcnow)

    ring = relationship("FraudRing", back_populates="members")


class TrainingLabel(Base):
    """
    Ground-truth label captured from analyst feedback (via alert resolution).
    Feeds the periodic model retraining job in app/retrain.py — this is the
    feedback loop that lets the anomaly model improve over time instead of
    staying frozen at its initial synthetic-data fit.
    """
    __tablename__ = "training_labels"

    id = Column(UUID(as_uuid=False), primary_key=True, default=gen_uuid)
    transaction_id = Column(UUID(as_uuid=False), ForeignKey("transactions.id"), nullable=False)
    amount = Column(Float, nullable=False)
    hour_of_day = Column(Integer, nullable=False)
    label = Column(String, nullable=False)  # "confirmed_fraud" / "false_positive"
    created_at = Column(DateTime, default=datetime.utcnow)


class AuditLog(Base):
    __tablename__ = "audit_log"

    id = Column(UUID(as_uuid=False), primary_key=True, default=gen_uuid)
    admin_email = Column(String, nullable=False)
    action = Column(String, nullable=False)  # e.g. "resolved_alert"
    target_id = Column(String, nullable=False)  # alert_id or txn_id
    timestamp = Column(DateTime, default=datetime.utcnow)
