from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_check():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_transactions_requires_auth():
    response = client.post(
        "/transactions",
        json={"user_id": "abc", "amount": 100, "merchant": "Test Store"},
    )
    # no Authorization header -> should be rejected, not allowed through
    assert response.status_code == 401
