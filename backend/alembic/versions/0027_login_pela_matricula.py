"""Login pela matrícula: funcionário sem e-mail entra com a matrícula da folha.

Acrescenta users.username (único, opcional) e deixa users.email opcional. Nenhum dado é apagado nem transformado.
A volta (downgrade) só funciona enquanto nenhum usuário estiver sem e-mail: de propósito, para não perder acessos.

Revision ID: 0027
Revises: 0026
"""

import sqlalchemy as sa

from alembic import op

revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("users") as b:
        b.add_column(sa.Column("username", sa.String(length=60), nullable=True))
        b.alter_column("email", existing_type=sa.String(length=320), nullable=True)
        b.create_index("ix_users_username", ["username"], unique=True)


def downgrade() -> None:
    with op.batch_alter_table("users") as b:
        b.drop_index("ix_users_username")
        b.alter_column("email", existing_type=sa.String(length=320), nullable=False)
        b.drop_column("username")
