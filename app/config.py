from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # Postgres
    database_url: str = "postgresql://fraud_user:fraud_pass@localhost:5432/fraud_db"

    # Redis
    redis_host: str = "localhost"
    redis_port: int = 6379
    redis_db: int = 0

    # RabbitMQ / Celery
    celery_broker_url: str = "amqp://guest:guest@localhost:5672//"
    celery_result_backend: str = "redis://localhost:6379/1"

    # Auth
    secret_key: str = "change-this-in-production"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 60

    # Fraud detection thresholds
    velocity_window_seconds: int = 300  # 5 min
    velocity_max_txns: int = 5
    fraud_score_threshold: int = 70

    # Fraud ring detection: how far back to look for shared card/device/IP,
    # and how many linked users trigger a ring alert.
    ring_lookback_hours: int = 72
    ring_min_members: int = 3

    # Model persistence + retraining
    model_dir: str = "./model_data"
    retrain_min_new_labels: int = 20

    class Config:
        env_file = ".env"
        protected_namespaces = ()  # allow the "model_dir" field name (pydantic reserves "model_*")


settings = Settings()
