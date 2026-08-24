from datetime import datetime
from typing import Optional

from pydantic import BaseModel, EmailStr, Field


class UserCreate(BaseModel):
    name: str
    email: EmailStr
    password: str


class UserOut(BaseModel):
    id: str
    name: str
    email: EmailStr
    risk_profile: str

    class Config:
        from_attributes = True


class TransactionCreate(BaseModel):
    user_id: str
    amount: float = Field(gt=0)
    merchant: str
    merchant_category: Optional[str] = None
    location: Optional[str] = None
    card_last4: Optional[str] = None
    device_id: Optional[str] = None
    ip_address: Optional[str] = None


class TransactionOut(BaseModel):
    id: str
    user_id: str
    amount: float
    merchant: str
    status: str
    fraud_score: float
    flagged: bool
    ring_flag: bool
    timestamp: datetime

    class Config:
        from_attributes = True


class TransactionIngestResponse(BaseModel):
    txn_id: str
    status: str
    instant_flag: Optional[str] = None


class AlertOut(BaseModel):
    id: str
    transaction_id: str
    reason: str
    severity: str
    resolved: bool
    verdict: str
    created_at: datetime

    class Config:
        from_attributes = True


class ResolveAlertRequest(BaseModel):
    note: Optional[str] = None
    verdict: Optional[str] = None  # "confirmed_fraud" | "false_positive"


class FraudRingOut(BaseModel):
    id: str
    shared_attribute: str
    shared_value: str
    member_count: int
    risk_score: float
    status: str
    created_at: datetime

    class Config:
        from_attributes = True


class RetrainResult(BaseModel):
    triggered: bool
    detail: Optional[dict] = None


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
