from passlib.context import CryptContext
from sqlalchemy.orm import Session

from app.models import User, Transaction, FraudAlert, TrainingLabel, FraudRing, AlertVerdict
from app.schemas import UserCreate, TransactionCreate

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def create_user(db: Session, user_in: UserCreate) -> User:
    user = User(
        name=user_in.name,
        email=user_in.email,
        hashed_password=pwd_context.hash(user_in.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def get_user_by_email(db: Session, email: str) -> User | None:
    return db.query(User).filter(User.email == email).first()


def create_transaction(db: Session, txn_in: TransactionCreate) -> Transaction:
    txn = Transaction(
        user_id=txn_in.user_id,
        amount=txn_in.amount,
        merchant=txn_in.merchant,
        merchant_category=txn_in.merchant_category,
        location=txn_in.location,
        card_last4=txn_in.card_last4,
        device_id=txn_in.device_id,
        ip_address=txn_in.ip_address,
    )
    db.add(txn)
    db.commit()
    db.refresh(txn)
    return txn


def get_transaction(db: Session, txn_id: str) -> Transaction | None:
    return db.query(Transaction).filter(Transaction.id == txn_id).first()


def list_flagged_transactions(db: Session, limit: int = 50):
    return (
        db.query(Transaction)
        .filter(Transaction.flagged == True)  # noqa: E712
        .order_by(Transaction.timestamp.desc())
        .limit(limit)
        .all()
    )


def list_alerts(db: Session, resolved: bool | None = None, limit: int = 50):
    q = db.query(FraudAlert)
    if resolved is not None:
        q = q.filter(FraudAlert.resolved == resolved)
    return q.order_by(FraudAlert.created_at.desc()).limit(limit).all()


def resolve_alert(
    db: Session, alert_id: str, note: str | None = None, verdict: str | None = None
) -> FraudAlert | None:
    alert = db.query(FraudAlert).filter(FraudAlert.id == alert_id).first()
    if not alert:
        return None

    alert.resolved = True
    alert.resolution_note = note
    if verdict in {AlertVerdict.confirmed_fraud.value, AlertVerdict.false_positive.value}:
        alert.verdict = verdict

        # Feed the retraining loop: record the underlying transaction's
        # features + the analyst's label as ground truth.
        txn = alert.transaction
        if txn is not None:
            db.add(TrainingLabel(
                transaction_id=txn.id,
                amount=txn.amount,
                hour_of_day=txn.timestamp.hour,
                label=verdict,
            ))

    db.commit()
    db.refresh(alert)
    return alert


def list_rings(db: Session, status: str | None = None, limit: int = 50):
    q = db.query(FraudRing)
    if status is not None:
        q = q.filter(FraudRing.status == status)
    return q.order_by(FraudRing.risk_score.desc()).limit(limit).all()


def count_training_labels(db: Session) -> int:
    return db.query(TrainingLabel).count()
