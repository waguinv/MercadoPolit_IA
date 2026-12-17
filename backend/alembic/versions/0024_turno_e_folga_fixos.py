"""Turno fixo e folga fixa por pessoa (combinado da escala).

Só acrescenta duas colunas opcionais em wf_employees: nada existente é apagado nem transformado.

Revision ID: 0024
Revises: 0023
"""

import sqlalchemy as sa

from alembic import op

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("wf_employees") as b:
        b.add_column(sa.Column("fixed_shift_id", sa.Uuid(), nullable=True))
        b.add_column(sa.Column("fixed_day_off", sa.Integer(), nullable=True))
        b.create_foreign_key("fk_wf_employees_fixed_shift_id", "wf_shift_templates", ["fixed_shift_id"], ["id"])


def downgrade() -> None:
    with op.batch_alter_table("wf_employees") as b:
        b.drop_constraint("fk_wf_employees_fixed_shift_id", type_="foreignkey")
        b.drop_column("fixed_day_off")
        b.drop_column("fixed_shift_id")
