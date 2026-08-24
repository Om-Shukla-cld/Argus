# 🔱 Argus — Real-Time Fraud Detection & Transaction Risk Engine

> **Argus** is a scalable transaction fraud-detection system that analyzes financial transactions in real time using **rule-based risk scoring, anomaly detection, Redis velocity checks, geolocation analysis, asynchronous processing, fraud-ring detection, and ML explainability**.

Argus simulates the backend infrastructure behind a modern banking/payment platform where every transaction is evaluated to determine whether it is **legitimate, suspicious, or potentially fraudulent**.

---

## 🚨 The Problem

Financial systems process thousands of transactions continuously. Detecting fraud is challenging because suspicious activity may not always appear in a single transaction.

For example:

> A user purchases a ₹50,000 phone from Mumbai.

The transaction itself might look normal.

But if the same user:

* made 8 transactions in the last 5 minutes,
* suddenly changed location from Mumbai to Tokyo,
* is using a device shared by several suspicious accounts,
* and the transaction amount is 5× higher than their normal spending,

the combined pattern becomes highly suspicious.

**Argus is designed to detect these patterns and generate an explainable risk score.**

---

# 🏗️ System Architecture

```text
                    ┌─────────────────┐
                    │  Client / API   │
                    └────────┬────────┘
                             │
                             ▼
                    ┌─────────────────┐
                    │    FastAPI      │
                    │   API Gateway   │
                    └────────┬────────┘
                             │
                    ┌────────▼────────┐
                    │  JWT Auth       │
                    └────────┬────────┘
                             │
              ┌──────────────┴──────────────┐
              │                             │
              ▼                             ▼
       ┌─────────────┐              ┌──────────────┐
       │    Redis    │              │  PostgreSQL  │
       │             │              │              │
       │ Velocity    │              │ Transactions │
       │ Geo Checks  │              │ Alerts       │
       └──────┬──────┘              │ Labels       │
              │                     └──────────────┘
              │
              ▼
       ┌─────────────┐
       │ RabbitMQ    │
       │ Task Queue  │
       └──────┬──────┘
              │
              ▼
       ┌─────────────┐
       │   Celery    │
       │   Workers   │
       └──────┬──────┘
              │
              ▼
       ┌────────────────────────┐
       │    Fraud Scoring       │
       │                        │
       │ Rule Engine            │
       │ Isolation Forest       │
       │ Fraud Ring Detection   │
       │ SHAP Explainability    │
       └───────────┬────────────┘
                   │
                   ▼
          ┌────────────────┐
          │ Risk Decision  │
          │                │
          │ 0-69  → Safe   │
          │ 70+   → Flag   │
          └───────┬────────┘
                  │
                  ▼
          ┌────────────────┐
          │ Alert Queue    │
          └────────────────┘
```

---

# 🔄 Transaction Lifecycle

Every transaction follows a multi-stage processing pipeline.

### 1. Transaction Request

The client sends transaction information such as:

```json
{
  "user_id": 123,
  "amount": 50000,
  "merchant": "Amazon",
  "location": "Mumbai",
  "device_id": "device_123"
}
```

---

### 2. Authentication

FastAPI validates the request using **JWT authentication**.

Only authenticated clients can submit transactions.

---

### 3. Real-Time Redis Checks

Argus performs low-latency checks using Redis.

#### ⚡ Velocity Detection

Checks how frequently a user is making transactions.

Example:

```text
User → 7 transactions → last 5 minutes
                    ↓
              Suspicious
```

#### 🌍 Geolocation Detection

Argus compares the current transaction location with the previous transaction.

Example:

```text
Mumbai
   ↓
2 minutes
   ↓
Tokyo

→ Impossible travel pattern
→ Increased risk
```

Redis is used because these checks require extremely fast access to recent transaction information.

---

### 4. Transaction Persistence

The transaction is stored in PostgreSQL with an initial status:

```text
PENDING
```

This provides durable transaction storage even while deeper analysis happens asynchronously.

---

### 5. Asynchronous Fraud Analysis

Instead of making the client wait for the complete fraud analysis:

```text
FastAPI
   ↓
RabbitMQ
   ↓
Celery Worker
   ↓
Fraud Analysis
```

The API can respond quickly while expensive processing happens in the background.

---

# 🧠 Fraud Scoring Engine

Argus combines multiple signals to calculate a **risk score between 0 and 100**.

```text
                 Transaction
                      │
          ┌───────────┴───────────┐
          ▼                       ▼
   Rule-Based Signals       ML Anomaly Detection
          │                       │
          └───────────┬───────────┘
                      ▼
                Risk Score
                      │
               ┌──────┴──────┐
               ▼             ▼
            < 70            ≥ 70
             │               │
            Safe           Flagged
```

### Rule-Based Detection

Examples of risk signals:

* Unusually large transaction amount
* High-risk location
* Excessive transaction frequency
* Impossible geographic movement
* Suspicious device/IP patterns

Each rule contributes to the final risk score.

---

### 🤖 Isolation Forest

Argus uses **Isolation Forest** for anomaly detection.

Instead of requiring every fraud pattern to be explicitly defined, the model learns what normal transaction behavior looks like.

Transactions that significantly deviate from normal behavior are treated as anomalies.

```text
Normal Transactions
      ↓
Learn behavioral pattern
      ↓
New Transaction
      ↓
Deviation detected?
      ↓
Anomaly Score
```

---

# 🕸️ Fraud Ring Detection

Fraud does not always happen through one suspicious account.

Multiple accounts can cooperate to perform fraud.

For example:

```text
        User A
          │
          │
      Card / Device
       /          \
      ▼            ▼
   User B        User C
      │            │
      └─────┬──────┘
            ▼
       Suspicious Ring
```

Argus analyzes relationships between:

* Users
* Cards
* Devices
* IP addresses

If multiple accounts share suspicious identifiers, Argus can identify them as a potential **fraud ring**.

---

# 🔁 ML Feedback Loop

A fraud model should improve as new real-world examples become available.

Argus stores analyst decisions in the `training_labels` table.

```text
Transaction
     ↓
Model Prediction
     ↓
Human Analyst
     ↓
┌───────────────┐
│ Fraud / Legit │
└───────┬───────┘
        ↓
 Training Labels
        ↓
Periodic Retraining
        ↓
Improved Model
```

A scheduled background task retrains the model using newly labeled transactions.

This creates a continuous **feedback loop between human decisions and machine learning**.

---

# 🔍 Explainable AI with SHAP

A fraud system should not only answer:

> **"Why was this transaction flagged?"**

Argus uses **SHAP (SHapley Additive exPlanations)** to explain model predictions.

Instead of returning only:

```text
Risk Score: 78
```

the system can provide feature-level explanations such as:

```text
Transaction Amount    → High contribution
Transaction Time      → Moderate contribution
Location              → High contribution
Transaction Frequency → Moderate contribution
```

This makes the fraud detection pipeline more transparent and useful for analysts and compliance teams.

---

# 🧰 Tech Stack

| Technology       | Purpose                             |
| ---------------- | ----------------------------------- |
| **Python**       | Core backend & ML logic             |
| **FastAPI**      | REST API                            |
| **Pydantic**     | Request/data validation             |
| **JWT**          | Authentication                      |
| **PostgreSQL**   | Persistent transaction & fraud data |
| **Redis**        | Real-time velocity & geo checks     |
| **RabbitMQ**     | Message broker                      |
| **Celery**       | Asynchronous background processing  |
| **Scikit-learn** | Isolation Forest anomaly detection  |
| **SHAP**         | ML explainability                   |
| **Docker**       | Containerization                    |

---

# 📂 Project Structure

```text
argus/
│
├── app/
│   ├── main.py
│   ├── auth.py
│   ├── velocity.py
│   ├── scoring.py
│   ├── fraud_ring.py
│   └── ...
│
├── models/
│   └── ...
│
├── workers/
│   └── ...
│
├── tests/
│   └── ...
│
├── docker-compose.yml
├── requirements.txt
└── README.md
```

---

# 🚀 Key Features

* ⚡ Real-time transaction processing
* 🔐 JWT-based authentication
* 🚦 Transaction velocity detection
* 🌍 Geolocation / impossible-travel detection
* 🧠 Rule-based fraud scoring
* 🤖 Isolation Forest anomaly detection
* 🕸️ Fraud-ring detection
* 🔄 Automated ML feedback loop
* 🔍 SHAP-based explainability
* 📨 RabbitMQ message queues
* ⚙️ Celery asynchronous workers
* 🗄️ PostgreSQL persistent storage
* 🚀 Redis low-latency processing
* 🐳 Dockerized deployment

---

# 🎯 Risk Decision

Argus converts multiple fraud signals into a unified risk score.

```text
0 ─────────────────────── 69 ─────── 100
│                           │
│          SAFE             │  FLAGGED
│                           │
└───────────────────────────┴──────────
```

Current decision threshold:

```text
Risk Score < 70  → Safe
Risk Score ≥ 70  → Flagged
```

The threshold can be configured based on the requirements of the application.

---

# 💡 Why Argus?

Traditional rule-based systems can detect known fraud patterns, but they may struggle with new or evolving attack patterns.

Argus combines:

```text
Real-Time Signals
        +
Rule Engine
        +
Machine Learning
        +
Relationship Analysis
        +
Explainable AI
        +
Human Feedback
```

This creates a more complete fraud-detection pipeline rather than relying on a single model.

---

# 🔮 Future Improvements

Potential extensions include:

* Kafka-based event streaming
* Real-time feature store
* Graph database for advanced fraud-ring detection
* Online ML inference
* Model versioning
* Feature drift detection
* Risk-based authentication
* Admin fraud investigation dashboard
* Email/SMS/Slack alert integrations
* Distributed deployment with Kubernetes
* Prometheus + Grafana monitoring
* API rate limiting
* Circuit breakers and fault tolerance

---

# 🏁 Getting Started

### Clone the repository

```bash
git clone <your-repository-url>
cd argus
```

### Install dependencies

```bash
pip install -r requirements.txt
```

### Start infrastructure

If using Docker:

```bash
docker compose up -d
```

This can start the required infrastructure such as:

```text
PostgreSQL
Redis
RabbitMQ
```

### Start FastAPI

```bash
uvicorn app.main:app --reload
```

API documentation will be available through FastAPI's Swagger UI.

---

# 🧪 Example Flow

```text
₹50,000 Transaction
        ↓
JWT Authentication
        ↓
Redis Velocity Check
        ↓
Redis Geo Check
        ↓
PostgreSQL → PENDING
        ↓
RabbitMQ
        ↓
Celery Worker
        ↓
┌─────────────────────────────┐
│ Rule Engine                 │
│ Isolation Forest            │
│ Fraud Ring Detection        │
└──────────────┬──────────────┘
               ↓
          Risk Score = 82
               ↓
            FLAGGED
               ↓
        SHAP Explanation
               ↓
          Alert Generated
```

---

# 📌 Disclaimer

Argus is an educational/system-design project that simulates the architecture of a financial fraud-detection system. It is **not intended for production financial transactions or real banking infrastructure without additional security, compliance, reliability, and regulatory controls**.

---

## 👨‍💻 Project

**Argus — Real-Time Fraud Detection & Transaction Risk Engine**

Built to explore:

**Distributed Systems • Backend Engineering • Event-Driven Architecture • Machine Learning • Fraud Detection • Explainable AI • System Design**
