"""Segunda folga fixa por pessoa (ex.: folga combinada no domingo e na terça).

Só acrescenta uma coluna opcional em wf_employees: nada existente é apagado nem transformado.

Revision ID: 0025
Revises: 0024
"""

import sqlalchemy as sa

from alembic import op

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("wf_employees") as b:
        b.add_column(sa.Column("fixed_day_off_2", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("wf_employees") as b:
        b.drop_column("fixed_day_off_2")
