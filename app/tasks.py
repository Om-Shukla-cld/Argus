import logging

from app.celery_app import celery_app
from app.config import settings
from app.database import SessionLocal
from app.fraud_ring import check_user_in_ring, persist_ring
from app.models import Transaction, TransactionStatus, FraudAlert, User
from app.retrain import retrain_if_ready
from app.scoring import compute_fraud_score
from app.velocity import get_recent_avg_amount, record_amount

logger = logging.getLogger(__name__)


@celery_app.task(name="app.tasks.score_transaction", bind=True, max_retries=3)
def score_transaction(self, txn_id: str):
    db = SessionLocal()
    try:
        txn = db.query(Transaction).filter(Transaction.id == txn_id).first()
        if not txn:
            logger.warning("Transaction %s not found for scoring", txn_id)
            return

        avg_amount = get_recent_avg_amount(txn.user_id)
        record_amount(txn.user_id, txn.amount)

        # Fraud ring check: is this user linked to other users via a
        # shared card/device/IP? Cheap enough to run per-transaction since
        # it's scoped to this user's attributes, not a full graph rebuild.
        ring_match = check_user_in_ring(db, txn.user_id)
        ring_flag = ring_match is not None
        if ring_match:
            transaction_lookup = {u: txn.id for u in ring_match["member_user_ids"]}
            persist_ring(db, ring_match, transaction_lookup)

        score, reasons = compute_fraud_score(
            amount=txn.amount,
            avg_amount=avg_amount,
            merchant_category=txn.merchant_category,
            location=txn.location,
            velocity_flag=getattr(txn, "_velocity_flag", None),
            geo_flag=getattr(txn, "_geo_flag", None),
            timestamp=txn.timestamp,
            ring_flag=ring_flag,
        )

        txn.fraud_score = score
        txn.ring_flag = ring_flag
        txn.flagged = score >= settings.fraud_score_threshold
        txn.status = (
            TransactionStatus.flagged if txn.flagged else TransactionStatus.approved
        )
        db.commit()

        if txn.flagged:
            alert = FraudAlert(
                transaction_id=txn.id,
                reason="; ".join(reasons) if reasons else "Score threshold exceeded",
                severity="high" if score >= 90 else "medium",
            )
            db.add(alert)
            db.commit()
            celery_app.send_task("app.tasks.send_fraud_alert", args=[str(alert.id)])

        logger.info(
            "Scored txn %s -> %s (flagged=%s, ring_flag=%s)",
            txn_id, score, txn.flagged, ring_flag,
        )
    except Exception as exc:
        db.rollback()
        raise self.retry(exc=exc)
    finally:
        db.close()


@celery_app.task(name="app.tasks.send_fraud_alert", bind=True, max_retries=3)
def send_fraud_alert(self, alert_id: str):
    """
    In production this would call an email/SMS/webhook provider.
    Kept as a stub with logging + a hook point so it's easy to wire
    up SES/SendGrid/Slack webhook later.
    """
    db = SessionLocal()
    try:
        alert = db.query(FraudAlert).filter(FraudAlert.id == alert_id).first()
        if not alert:
            return
        txn = alert.transaction
        user = db.query(User).filter(User.id == txn.user_id).first()

        logger.warning(
            "[FRAUD ALERT] severity=%s user=%s txn=%s amount=%s reason=%s",
            alert.severity, user.email if user else "?", txn.id, txn.amount, alert.reason,
        )
        # e.g. send_email(to=security_team, subject=..., body=...)
        # e.g. requests.post(SLACK_WEBHOOK_URL, json={...})
    except Exception as exc:
        raise self.retry(exc=exc)
    finally:
        db.close()


@celery_app.task(name="app.tasks.retrain_fraud_model")
def retrain_fraud_model():
    """
    Runs on a schedule (see celery beat config in app.celery_app). Checks
    whether enough new analyst-labeled feedback has accumulated since the
    last training run and, if so, retrains + persists a new anomaly model.
    Safe to run frequently — it's a no-op if there isn't enough new data.
    """
    db = SessionLocal()
    try:
        result = retrain_if_ready(db)
        if result:
            logger.info("Scheduled retrain completed: %s", result)
        else:
            logger.info("Scheduled retrain skipped: not enough new feedback yet")
        return result
    finally:
        db.close()
