"""Chave da IA colada pela tela (cifrada no banco).

Só acrescenta colunas que aceitam vazio em ai_settings: nada é apagado nem transformado.

Revision ID: 0021
Revises: 0020
"""

import sqlalchemy as sa

from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("ai_settings") as b:
        b.add_column(sa.Column("api_key_encrypted", sa.Text(), nullable=True))
        b.add_column(sa.Column("api_key_hint", sa.String(length=8), nullable=True))
        b.add_column(sa.Column("api_key_set_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("ai_settings") as b:
        b.drop_column("api_key_set_at")
        b.drop_column("api_key_hint")
        b.drop_column("api_key_encrypted")
