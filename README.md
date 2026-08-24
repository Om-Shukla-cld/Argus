# Fraud & Anomaly Detection System

A real-time transaction monitoring backend that ingests transactions, runs
instant velocity/geo checks in Redis, then scores each transaction
asynchronously (rule-based + a lightweight ML anomaly model) via a
Celery + RabbitMQ pipeline, storing everything in Postgres.

## Architecture

```
Client → FastAPI (JWT-auth ingestion, Redis velocity/geo check)
       → Postgres (raw transaction saved, status=pending)
       → RabbitMQ (scoring_queue) → Celery worker (rule + ML scoring)
       → Postgres (score + status updated)
       → RabbitMQ (alert_queue) → Celery worker (alerting, if flagged)
```

**Why async?** Fraud scoring involves multiple rule checks and a model
inference call — too slow to block the HTTP response. Redis handles the
cheap, latency-critical checks (velocity, impossible travel) synchronously
so a caller gets an instant `instant_flag`, while the more expensive full
score comes from the background pipeline.

## Stack

| Layer | Tech |
|---|---|
| API | FastAPI, Pydantic |
| Auth | JWT/OAuth2 (python-jose, passlib) |
| DB | PostgreSQL, SQLAlchemy, Alembic migrations |
| Cache / real-time checks | Redis |
| Async pipeline | Celery workers, RabbitMQ broker |
| Scoring | Rule engine + scikit-learn IsolationForest |
| Tests | Pytest, fakeredis |
| Infra | Docker, docker-compose, Nginx reverse proxy |
| CI/CD | GitHub Actions |
| Deploy target | AWS (ECS/EC2 + RDS + ElastiCache + Amazon MQ) |

## Running locally

```bash
cp .env.example .env
docker-compose up --build
```

- API: http://localhost:8000/docs (Swagger UI)
- Through Nginx: http://localhost/
- RabbitMQ management UI: http://localhost:15672 (guest/guest)

Apply migrations (first run):
```bash
docker-compose exec api alembic upgrade head
```

## Example flow

```bash
# 1. Register + login
curl -X POST localhost:8000/auth/register -H "Content-Type: application/json" \
  -d '{"name":"Om","email":"om@example.com","password":"secret123"}'

curl -X POST localhost:8000/auth/login \
  -d "username=om@example.com&password=secret123"

# 2. Submit a transaction (use the returned access_token as Bearer)
curl -X POST localhost:8000/transactions \
  -H "Authorization: Bearer <token>" -H "Content-Type: application/json" \
  -d '{"user_id":"<user_id>","amount":15000,"merchant":"Random Store","location":"unknown"}'

# 3. Check flagged transactions / alerts
curl localhost:8000/transactions/flagged/list -H "Authorization: Bearer <token>"
curl localhost:8000/alerts -H "Authorization: Bearer <token>"
```

## Running tests

```bash
pip install -r requirements.txt
pytest -v
```

## Advanced features

### 1. Fraud ring detection (`app/fraud_ring.py`)
Per-transaction scoring only catches fraud that looks wrong on its own. This
builds a graph per shared attribute (`card_last4`, `device_id`, `ip_address`)
— an edge links two users who share a value within `ring_lookback_hours` — and
flags any connected cluster of `ring_min_members` or more distinct users as a
possible fraud ring. Runs automatically during scoring (`app/tasks.py`) and
persists to `fraud_rings` / `fraud_ring_members` so analysts can review it.

```bash
curl localhost:8000/rings -H "Authorization: Bearer <token>"
curl -X POST localhost:8000/rings/scan -H "Authorization: Bearer <token>"
```

### 2. Feedback loop + model retraining (`app/retrain.py`, `app/model_store.py`)
The IsolationForest no longer trains once at import time and stays frozen.
When an analyst resolves an alert with a verdict, that becomes a
`TrainingLabel` (amount, hour, confirmed_fraud/false_positive). A scheduled
Celery beat task (every 6h, see `app/celery_app.py`) retrains the model once
enough new labels exist, folding `false_positive` transactions into the
"normal" training set and persisting the new model via `app/model_store.py`
so API + worker processes pick it up without a redeploy.

```bash
curl -X POST "localhost:8000/alerts/<alert_id>/resolve" \
  -H "Authorization: Bearer <token>" -H "Content-Type: application/json" \
  -d '{"note":"checked with cardholder","verdict":"false_positive"}'

curl localhost:8000/model/status -H "Authorization: Bearer <token>"
curl -X POST "localhost:8000/model/retrain?force=true" -H "Authorization: Bearer <token>"
```

### 3. Explainable ML scoring via SHAP (`app/explainability.py`)
The ML anomaly score used to be an opaque number. Flagged transactions now
get a feature-level breakdown (e.g. "amount contributed 63% of the anomaly
signal") folded into the alert's `reason`, using a permutation-based
`shap.Explainer` around `IsolationForest.decision_function`. Never raises —
falls back to no explanation rather than failing the scoring pipeline.

## Design notes / talking points for interviews

- **Redis vs RabbitMQ**: Redis is used for cheap, ephemeral, low-latency
  counters (velocity, last-known-location) that need to run synchronously
  in the request path. RabbitMQ is used as a durable task broker for
  Celery — messages survive worker crashes, and dead-letter/retry
  semantics apply to scoring/alerting tasks.
- **Separate queues** (`scoring_queue`, `alert_queue`) so alerting isn't
  blocked behind a backlog of routine scoring jobs.
- **Alembic migrations** are checked in individually (see
  `alembic/versions/`) rather than one big schema dump, to show schema
  evolution the way it happens in a real team.
- **Hybrid scoring**: explainable rules (easy to tune, audit, and explain
  to a compliance team) blended with an IsolationForest anomaly score to
  catch patterns rules don't cover — now also boosted by fraud-ring
  linkage and made auditable via SHAP.
- **Why per-attribute ring graphs instead of one merged graph**: keeps a
  ring's `shared_attribute` meaningful. Merging card/device/IP into one
  graph would connect unrelated users on a weak signal (shared IP) just
  because two *other* users share a strong one (same card).
- **Why IsolationForest retraining only uses false_positive labels for
  the "normal" set**: it's an anomaly detector trained on what normal
  looks like, not a fraud/not-fraud classifier — confirmed_fraud labels
  are tracked for visibility but deliberately not fit as "normal".
