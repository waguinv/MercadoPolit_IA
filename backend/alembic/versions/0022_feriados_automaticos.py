"""Feriados automáticos: regra de repetição e dispensa por ano.

Só acrescenta colunas em wf_holidays: nada é apagado nem transformado. Feriados já cadastrados
ficam como estão (sem repetição e ativos).

Revision ID: 0022
Revises: 0021
"""

import sqlalchemy as sa

from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("wf_holidays") as b:
        b.add_column(sa.Column("rule", sa.String(length=20), nullable=True))
        b.add_column(sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()))


def downgrade() -> None:
    with op.batch_alter_table("wf_holidays") as b:
        b.drop_column("is_active")
        b.drop_column("rule")
