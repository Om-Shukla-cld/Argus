"""fraud ring detection + feedback-loop retraining tables/columns

Revision ID: 0002
Revises: 0001
Create Date: 2026-08-24

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    # --- transactions: fields needed for fraud-ring linkage ---
    op.add_column("transactions", sa.Column("device_id", sa.String, nullable=True))
    op.add_column("transactions", sa.Column("ip_address", sa.String, nullable=True))
    op.add_column("transactions", sa.Column("ring_flag", sa.Boolean, server_default=sa.false()))
    op.create_index("ix_transactions_device_id", "transactions", ["device_id"])
    op.create_index("ix_transactions_ip_address", "transactions", ["ip_address"])

    # --- fraud_alerts: structured verdict for the retraining feedback loop ---
    op.add_column(
        "fraud_alerts",
        sa.Column("verdict", sa.String, server_default="pending"),
    )

    # --- fraud_rings + fraud_ring_members ---
    op.create_table(
        "fraud_rings",
        sa.Column("id", UUID(as_uuid=False), primary_key=True),
        sa.Column("shared_attribute", sa.String, nullable=False),
        sa.Column("shared_value", sa.String, nullable=False),
        sa.Column("member_count", sa.Integer, default=0),
        sa.Column("risk_score", sa.Float, default=0.0),
        sa.Column("status", sa.String, server_default="open"),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_fraud_rings_shared_value", "fraud_rings", ["shared_value"])

    op.create_table(
        "fraud_ring_members",
        sa.Column("id", UUID(as_uuid=False), primary_key=True),
        sa.Column("ring_id", UUID(as_uuid=False), sa.ForeignKey("fraud_rings.id"), nullable=False),
        sa.Column("user_id", UUID(as_uuid=False), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("transaction_id", UUID(as_uuid=False), sa.ForeignKey("transactions.id"), nullable=False),
        sa.Column("added_at", sa.DateTime, nullable=False),
    )

    # --- training_labels: analyst feedback for model retraining ---
    op.create_table(
        "training_labels",
        sa.Column("id", UUID(as_uuid=False), primary_key=True),
        sa.Column("transaction_id", UUID(as_uuid=False), sa.ForeignKey("transactions.id"), nullable=False),
        sa.Column("amount", sa.Float, nullable=False),
        sa.Column("hour_of_day", sa.Integer, nullable=False),
        sa.Column("label", sa.String, nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )


def downgrade():
    op.drop_table("training_labels")
    op.drop_table("fraud_ring_members")
    op.drop_index("ix_fraud_rings_shared_value", table_name="fraud_rings")
    op.drop_table("fraud_rings")
    op.drop_column("fraud_alerts", "verdict")
    op.drop_index("ix_transactions_ip_address", table_name="transactions")
    op.drop_index("ix_transactions_device_id", table_name="transactions")
    op.drop_column("transactions", "ring_flag")
    op.drop_column("transactions", "ip_address")
    op.drop_column("transactions", "device_id")
