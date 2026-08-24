from celery import Celery
from celery.schedules import crontab

from app.config import settings

celery_app = Celery(
    "fraud_detection",
    broker=settings.celery_broker_url,       # RabbitMQ
    backend=settings.celery_result_backend,  # Redis
    include=["app.tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_routes={
        "app.tasks.score_transaction": {"queue": "scoring_queue"},
        "app.tasks.send_fraud_alert": {"queue": "alert_queue"},
        "app.tasks.retrain_fraud_model": {"queue": "scoring_queue"},
    },
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_default_retry_delay=10,
    # Feedback-loop retraining: check every 6 hours whether enough new
    # analyst-labeled alerts have accumulated to justify a retrain. Cheap
    # to run on this cadence since retrain_if_ready no-ops when there
    # isn't enough new data (see app.retrain).
    beat_schedule={
        "retrain-fraud-model-periodically": {
            "task": "app.tasks.retrain_fraud_model",
            "schedule": crontab(minute=0, hour="*/6"),
        },
    },
)
