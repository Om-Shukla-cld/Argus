from fastapi import FastAPI, Depends, HTTPException
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app import crud, schemas
from app.auth import authenticate_user, create_access_token, get_current_user
from app.celery_app import celery_app
from app.database import Base, engine, get_db
from app.fraud_ring import detect_all_rings
from app.model_store import get_model_metadata
from app.models import User
from app.retrain import retrain_if_ready
from app.velocity import check_velocity, check_geo_jump

try:
    # Convenience for local/dev only — real deployments should rely on
    # Alembic migrations (`alembic upgrade head`) instead.
    Base.metadata.create_all(bind=engine)
except Exception:
    pass

app = FastAPI(
    title="Fraud & Anomaly Detection API",
    description="Real-time transaction ingestion with async fraud scoring pipeline",
    version="1.1.0",
)


@app.get("/health")
def health():
    return {"status": "ok"}


# ---------- Auth ----------

@app.post("/auth/register", response_model=schemas.UserOut, status_code=201)
def register(user_in: schemas.UserCreate, db: Session = Depends(get_db)):
    if crud.get_user_by_email(db, user_in.email):
        raise HTTPException(400, "Email already registered")
    return crud.create_user(db, user_in)


@app.post("/auth/login", response_model=schemas.Token)
def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = authenticate_user(db, form_data.username, form_data.password)
    if not user:
        raise HTTPException(401, "Incorrect email or password")
    token = create_access_token({"sub": user.email})
    return {"access_token": token}


# ---------- Transactions ----------

@app.post("/transactions", response_model=schemas.TransactionIngestResponse, status_code=202)
def ingest_transaction(
    txn_in: schemas.TransactionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Fast path: synchronous Redis velocity/geo checks (milliseconds),
    persist the raw transaction, then hand off to the async Celery/RabbitMQ
    pipeline for deeper rule + ML scoring (including fraud-ring linkage
    and SHAP explanation). Client gets an immediate response.
    """
    velocity_flag = check_velocity(txn_in.user_id)
    geo_flag = check_geo_jump(txn_in.user_id, txn_in.location or "unknown")

    txn = crud.create_transaction(db, txn_in)

    # stash instant flags for the worker to weigh into the final score
    celery_app.send_task(
        "app.tasks.score_transaction",
        args=[str(txn.id)],
        kwargs={},
    )

    instant_flag = velocity_flag or geo_flag
    return schemas.TransactionIngestResponse(
        txn_id=str(txn.id), status="processing", instant_flag=instant_flag
    )


@app.get("/transactions/{txn_id}", response_model=schemas.TransactionOut)
def get_transaction(
    txn_id: str, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)
):
    txn = crud.get_transaction(db, txn_id)
    if not txn:
        raise HTTPException(404, "Transaction not found")
    return txn


@app.get("/transactions/flagged/list", response_model=list[schemas.TransactionOut])
def get_flagged_transactions(
    db: Session = Depends(get_db), current_user: User = Depends(get_current_user)
):
    return crud.list_flagged_transactions(db)


# ---------- Alerts (admin review) ----------

@app.get("/alerts", response_model=list[schemas.AlertOut])
def get_alerts(
    resolved: bool | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return crud.list_alerts(db, resolved=resolved)


@app.post("/alerts/{alert_id}/resolve", response_model=schemas.AlertOut)
def resolve_alert(
    alert_id: str,
    body: schemas.ResolveAlertRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Analyst review endpoint. Beyond just marking an alert resolved, an
    explicit `verdict` (confirmed_fraud / false_positive) is captured as
    a TrainingLabel — this is the feedback signal app.retrain.py uses to
    periodically improve the anomaly model instead of it staying frozen
    at its initial synthetic-data fit.
    """
    alert = crud.resolve_alert(db, alert_id, note=body.note, verdict=body.verdict)
    if not alert:
        raise HTTPException(404, "Alert not found")
    return alert


# ---------- Fraud rings ----------

@app.get("/rings", response_model=list[schemas.FraudRingOut])
def get_fraud_rings(
    db: Session = Depends(get_db), current_user: User = Depends(get_current_user)
):
    """
    Currently-persisted fraud rings (clusters of users linked by a shared
    card/device/IP), most-suspicious first. Populated as transactions get
    scored — see app.fraud_ring / app.tasks.score_transaction.
    """
    return crud.list_rings(db)


@app.post("/rings/scan", response_model=list[schemas.FraudRingOut])
def scan_for_rings(
    db: Session = Depends(get_db), current_user: User = Depends(get_current_user)
):
    """On-demand full scan across all users/attributes (rather than the
    lighter per-transaction check that runs automatically during scoring).
    Useful for an admin dashboard 'refresh' button."""
    from app.fraud_ring import persist_ring
    from app.models import Transaction

    rings = detect_all_rings(db)
    persisted = []
    for ring in rings:
        # attach a representative transaction id per member for the join table
        lookup = {}
        for user_id in ring["member_user_ids"]:
            txn = (
                db.query(Transaction)
                .filter(Transaction.user_id == user_id)
                .order_by(Transaction.timestamp.desc())
                .first()
            )
            if txn:
                lookup[user_id] = txn.id
        persisted.append(persist_ring(db, ring, lookup))
    return persisted


# ---------- Model / retraining ----------

@app.get("/model/status")
def model_status(current_user: User = Depends(get_current_user)):
    return get_model_metadata()


@app.post("/model/retrain", response_model=schemas.RetrainResult)
def trigger_retrain(
    force: bool = False,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Manually trigger the same retrain logic the periodic Celery beat
    task runs, e.g. for demoing the feedback loop without waiting 6 hours."""
    result = retrain_if_ready(db, force=force)
    return schemas.RetrainResult(triggered=result is not None, detail=result)
