"""Férias e afastamentos por pessoa (inclui férias adiantadas a descontar).

Só cria a tabela wf_leaves: nada existente é apagado nem transformado.

Revision ID: 0023
Revises: 0022
"""

import sqlalchemy as sa

from alembic import op

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "wf_leaves",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("ends_on", sa.Date(), nullable=False),
        sa.Column("advance_days_deducted", sa.Integer(), server_default="0", nullable=False),
        sa.Column("note", sa.String(length=300), nullable=True),
        sa.Column("client_request_id", sa.String(length=64), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_by", sa.Uuid(), nullable=True),
        sa.Column("cancel_reason", sa.String(length=300), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"]),
        sa.ForeignKeyConstraint(["employee_id"], ["wf_employees.id"]),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["cancelled_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "client_request_id", name="uq_wf_leave_request"),
    )
    op.create_index("ix_wf_leaves_organization_id", "wf_leaves", ["organization_id"])
    op.create_index("ix_wf_leaves_store_id", "wf_leaves", ["store_id"])
    op.create_index("ix_wf_leaves_employee_id", "wf_leaves", ["employee_id"])


def downgrade() -> None:
    op.drop_index("ix_wf_leaves_employee_id", table_name="wf_leaves")
    op.drop_index("ix_wf_leaves_store_id", table_name="wf_leaves")
    op.drop_index("ix_wf_leaves_organization_id", table_name="wf_leaves")
    op.drop_table("wf_leaves")
