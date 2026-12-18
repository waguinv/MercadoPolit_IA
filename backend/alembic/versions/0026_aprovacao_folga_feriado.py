"""Aprovação do gerente na folga de feriado trabalhado (célula "compensa" da grade).

Só acrescenta duas colunas opcionais em wf_assignments: nada existente é apagado nem transformado.

Revision ID: 0026
Revises: 0025
"""

import sqlalchemy as sa

from alembic import op

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("wf_assignments") as b:
        b.add_column(sa.Column("approved_by", sa.Uuid(), nullable=True))
        b.add_column(sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True))
        b.create_foreign_key("fk_wf_assignments_approved_by", "users", ["approved_by"], ["id"])


def downgrade() -> None:
    with op.batch_alter_table("wf_assignments") as b:
        b.drop_constraint("fk_wf_assignments_approved_by", type_="foreignkey")
        b.drop_column("approved_at")
        b.drop_column("approved_by")
