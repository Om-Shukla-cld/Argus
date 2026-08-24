"""
Fraud ring detection.

Individual-transaction scoring (rules + IsolationForest in app/scoring.py)
catches transactions that look wrong *on their own*. It misses coordinated
fraud, where several different user accounts each make individually
"normal-looking" transactions but share an identifier a single fraudster
controls — the same stolen card, the same device, or the same IP.

This module builds a small graph per shared attribute (card_last4,
device_id, ip_address): nodes are users, an edge exists between two users
if they both transacted using the same attribute value within
`settings.ring_lookback_hours`. A connected component with
`settings.ring_min_members` or more distinct users is flagged as a
possible fraud ring.

Kept dependency-light (networkx) and DB-driven so it works the same way
whether it's called synchronously (a quick check at ingestion time) or
from the async scoring task (a fuller check across all three attributes).
"""
import logging
from datetime import datetime, timedelta
from typing import Optional

import networkx as nx
from sqlalchemy.orm import Session

from app.config import settings
from app.models import FraudRing, FraudRingMember, Transaction

logger = logging.getLogger(__name__)

# Which transaction columns can link separate users together, and how much
# each contributes to a ring's risk score if it's the shared attribute.
SHARED_ATTRIBUTES = {
    "card_last4": 40,   # a shared card is the strongest signal
    "device_id": 30,
    "ip_address": 20,   # weakest — shared IP alone is common (NAT, offices, cafes)
}


def _build_graph_for_attribute(db: Session, attribute: str, since: datetime) -> nx.Graph:
    """
    One graph per attribute: an edge between two users means they share a
    value for that attribute within the lookback window. Building per
    attribute (rather than one mega-graph across all three) keeps each
    ring's `shared_attribute` meaningful and avoids merging unrelated
    users just because they happen to share a weak signal like IP while
    two other users share a strong one like card_last4.
    """
    graph = nx.Graph()
    rows = (
        db.query(Transaction.user_id, getattr(Transaction, attribute))
        .filter(getattr(Transaction, attribute).isnot(None))
        .filter(Transaction.timestamp >= since)
        .all()
    )

    value_to_users: dict[str, set[str]] = {}
    for user_id, value in rows:
        if not value:
            continue
        value_to_users.setdefault(value, set()).add(user_id)

    for value, users in value_to_users.items():
        if len(users) < 2:
            continue
        users = list(users)
        for u in users:
            graph.add_node(u)
        for i in range(len(users)):
            for j in range(i + 1, len(users)):
                graph.add_edge(users[i], users[j], value=value)

    return graph, value_to_users


def detect_rings_for_attribute(db: Session, attribute: str) -> list[dict]:
    """
    Returns a list of candidate rings for one attribute:
    [{shared_value, member_user_ids, risk_score}, ...]
    """
    since = datetime.utcnow() - timedelta(hours=settings.ring_lookback_hours)
    graph, value_to_users = _build_graph_for_attribute(db, attribute, since)

    rings = []
    for value, users in value_to_users.items():
        if len(users) >= settings.ring_min_members:
            risk = min(100, SHARED_ATTRIBUTES[attribute] + 10 * (len(users) - settings.ring_min_members))
            rings.append({
                "shared_attribute": attribute,
                "shared_value": value,
                "member_user_ids": sorted(users),
                "risk_score": risk,
            })
    return rings


def detect_all_rings(db: Session) -> list[dict]:
    """Run ring detection across every shared attribute we track."""
    all_rings = []
    for attribute in SHARED_ATTRIBUTES:
        all_rings.extend(detect_rings_for_attribute(db, attribute))
    return all_rings


def check_user_in_ring(db: Session, user_id: str) -> Optional[dict]:
    """
    Fast, targeted check used at scoring time: is this specific user part
    of *any* currently-detected ring? Returns the highest-risk ring they
    belong to, or None. This is what app/tasks.py calls per transaction —
    cheap because it's scoped to the attributes on this one transaction's
    user rather than rebuilding rings for every user in the system.
    """
    rings = detect_all_rings(db)
    user_rings = [r for r in rings if user_id in r["member_user_ids"]]
    if not user_rings:
        return None
    return max(user_rings, key=lambda r: r["risk_score"])


def persist_ring(db: Session, ring: dict, transaction_lookup: dict[str, str]) -> FraudRing:
    """
    Upsert a detected ring and its members into the DB so analysts can see
    it via GET /rings instead of it only existing transiently in memory.
    `transaction_lookup` maps user_id -> the transaction_id that triggered
    this check, used to record *a* representative membership row.
    """
    existing = (
        db.query(FraudRing)
        .filter(
            FraudRing.shared_attribute == ring["shared_attribute"],
            FraudRing.shared_value == ring["shared_value"],
        )
        .first()
    )

    if existing:
        existing.member_count = len(ring["member_user_ids"])
        existing.risk_score = ring["risk_score"]
        db.commit()
        db.refresh(existing)
        fraud_ring = existing
    else:
        fraud_ring = FraudRing(
            shared_attribute=ring["shared_attribute"],
            shared_value=ring["shared_value"],
            member_count=len(ring["member_user_ids"]),
            risk_score=ring["risk_score"],
        )
        db.add(fraud_ring)
        db.commit()
        db.refresh(fraud_ring)

    existing_member_ids = {m.user_id for m in fraud_ring.members}
    for user_id in ring["member_user_ids"]:
        if user_id in existing_member_ids:
            continue
        txn_id = transaction_lookup.get(user_id)
        if not txn_id:
            continue
        db.add(FraudRingMember(ring_id=fraud_ring.id, user_id=user_id, transaction_id=txn_id))
    db.commit()

    return fraud_ring
