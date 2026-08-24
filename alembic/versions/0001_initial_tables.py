"""initial tables: users, transactions, fraud_alerts, audit_log

Revision ID: 0001
Revises:
Create Date: 2026-08-23

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "users",
        sa.Column("id", UUID(as_uuid=False), primary_key=True),
        sa.Column("name", sa.String, nullable=False),
        sa.Column("email", sa.String, nullable=False, unique=True),
        sa.Column("hashed_password", sa.String, nullable=False),
        sa.Column("avg_transaction_amount", sa.Float, default=0.0),
        sa.Column("risk_profile", sa.String, default="normal"),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_users_email", "users", ["email"])

    txn_status = sa.Enum("pending", "approved", "flagged", "blocked", name="transactionstatus")
    txn_status.create(op.get_bind(), checkfirst=True)

    op.create_table(
        "transactions",
        sa.Column("id", UUID(as_uuid=False), primary_key=True),
        sa.Column("user_id", UUID(as_uuid=False), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("amount", sa.Float, nullable=False),
        sa.Column("merchant", sa.String, nullable=False),
        sa.Column("merchant_category", sa.String, nullable=True),
        sa.Column("location", sa.String, nullable=True),
        sa.Column("card_last4", sa.String, nullable=True),
        sa.Column("status", txn_status, nullable=False, server_default="pending"),
        sa.Column("fraud_score", sa.Float, default=0.0),
        sa.Column("flagged", sa.Boolean, default=False),
        sa.Column("timestamp", sa.DateTime, nullable=False),
    )
    op.create_index("ix_transactions_user_id", "transactions", ["user_id"])
    op.create_index("ix_transactions_timestamp", "transactions", ["timestamp"])

    op.create_table(
        "fraud_alerts",
        sa.Column("id", UUID(as_uuid=False), primary_key=True),
        sa.Column("transaction_id", UUID(as_uuid=False), sa.ForeignKey("transactions.id"), nullable=False),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("severity", sa.String, default="medium"),
        sa.Column("resolved", sa.Boolean, default=False),
        sa.Column("resolution_note", sa.Text, nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )

    op.create_table(
        "audit_log",
        sa.Column("id", UUID(as_uuid=False), primary_key=True),
        sa.Column("admin_email", sa.String, nullable=False),
        sa.Column("action", sa.String, nullable=False),
        sa.Column("target_id", sa.String, nullable=False),
        sa.Column("timestamp", sa.DateTime, nullable=False),
    )


def downgrade():
    op.drop_table("audit_log")
    op.drop_table("fraud_alerts")
    op.drop_table("transactions")
    sa.Enum(name="transactionstatus").drop(op.get_bind(), checkfirst=True)
    op.drop_index("ix_users_email", table_name="users")
    op.drop_table("users")
