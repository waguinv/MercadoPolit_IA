"""escalas: pedidos de ajuste do ponto (etapa 6.4d).

So cria uma tabela nova; nao apaga nem transforma dados.

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-16 12:15:46.072180
"""
from alembic import op
import sqlalchemy as sa


revision = '0020'
down_revision = '0019'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('wf_adjustment_requests',
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('store_id', sa.Uuid(), nullable=False),
    sa.Column('employee_id', sa.Uuid(), nullable=False),
    sa.Column('requested_by', sa.Uuid(), nullable=False),
    sa.Column('day', sa.Date(), nullable=False),
    sa.Column('kind', sa.String(length=30), nullable=False),
    sa.Column('punch_kind', sa.String(length=20), nullable=True),
    sa.Column('minute', sa.Integer(), nullable=True),
    sa.Column('reason', sa.String(length=500), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('decided_by', sa.Uuid(), nullable=True),
    sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('decision_note', sa.String(length=300), nullable=True),
    sa.Column('occurrence_id', sa.Uuid(), nullable=True),
    sa.Column('client_request_id', sa.String(length=64), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['decided_by'], ['users.id'], name='fk_wf_adjustment_decided_by'),
    sa.ForeignKeyConstraint(['employee_id'], ['wf_employees.id'], ),
    sa.ForeignKeyConstraint(['occurrence_id'], ['wf_occurrences.id'], name='fk_wf_adjustment_occurrence'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ),
    sa.ForeignKeyConstraint(['requested_by'], ['users.id'], ),
    sa.ForeignKeyConstraint(['store_id'], ['stores.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'client_request_id', name='uq_wf_adjustment_idem')
    )
    op.create_index(op.f('ix_wf_adjustment_requests_day'), 'wf_adjustment_requests', ['day'], unique=False)
    op.create_index(op.f('ix_wf_adjustment_requests_employee_id'), 'wf_adjustment_requests', ['employee_id'], unique=False)
    op.create_index(op.f('ix_wf_adjustment_requests_organization_id'), 'wf_adjustment_requests', ['organization_id'], unique=False)
    op.create_index(op.f('ix_wf_adjustment_requests_status'), 'wf_adjustment_requests', ['status'], unique=False)
    op.create_index(op.f('ix_wf_adjustment_requests_store_id'), 'wf_adjustment_requests', ['store_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_wf_adjustment_requests_store_id'), table_name='wf_adjustment_requests')
    op.drop_index(op.f('ix_wf_adjustment_requests_status'), table_name='wf_adjustment_requests')
    op.drop_index(op.f('ix_wf_adjustment_requests_organization_id'), table_name='wf_adjustment_requests')
    op.drop_index(op.f('ix_wf_adjustment_requests_employee_id'), table_name='wf_adjustment_requests')
    op.drop_index(op.f('ix_wf_adjustment_requests_day'), table_name='wf_adjustment_requests')
    op.drop_table('wf_adjustment_requests')
