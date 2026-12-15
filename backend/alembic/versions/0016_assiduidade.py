"""escalas: marcacoes de ponto, ocorrencias e substituicoes (etapa 6.4).

So cria tabelas novas; nao apaga nem transforma dados.

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-15 20:34:46.034007
"""
from alembic import op
import sqlalchemy as sa


revision = '0016'
down_revision = '0015'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('wf_occurrences',
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('store_id', sa.Uuid(), nullable=False),
    sa.Column('employee_id', sa.Uuid(), nullable=False),
    sa.Column('day', sa.Date(), nullable=False),
    sa.Column('kind', sa.String(length=30), nullable=False),
    sa.Column('minutes', sa.Integer(), nullable=True),
    sa.Column('corrected_kind', sa.String(length=20), nullable=True),
    sa.Column('corrected_minute', sa.Integer(), nullable=True),
    sa.Column('note', sa.String(length=500), nullable=True),
    sa.Column('decided_by', sa.Uuid(), nullable=False),
    sa.Column('decided_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('supersedes_id', sa.Uuid(), nullable=True),
    sa.Column('superseded', sa.Boolean(), nullable=False),
    sa.Column('client_request_id', sa.String(length=64), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['decided_by'], ['users.id'], ),
    sa.ForeignKeyConstraint(['employee_id'], ['wf_employees.id'], ),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ),
    sa.ForeignKeyConstraint(['store_id'], ['stores.id'], ),
    sa.ForeignKeyConstraint(['supersedes_id'], ['wf_occurrences.id'], name='fk_wf_occurrences_supersedes_id'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'client_request_id', name='uq_wf_occurrence_idem')
    )
    op.create_index(op.f('ix_wf_occurrences_day'), 'wf_occurrences', ['day'], unique=False)
    op.create_index(op.f('ix_wf_occurrences_employee_id'), 'wf_occurrences', ['employee_id'], unique=False)
    op.create_index(op.f('ix_wf_occurrences_organization_id'), 'wf_occurrences', ['organization_id'], unique=False)
    op.create_index(op.f('ix_wf_occurrences_store_id'), 'wf_occurrences', ['store_id'], unique=False)
    op.create_table('wf_punches',
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('store_id', sa.Uuid(), nullable=False),
    sa.Column('employee_id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('journey_day', sa.Date(), nullable=False),
    sa.Column('source', sa.String(length=20), nullable=False),
    sa.Column('location_status', sa.String(length=30), nullable=False),
    sa.Column('distance_m', sa.Integer(), nullable=True),
    sa.Column('client_request_id', sa.String(length=64), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['employee_id'], ['wf_employees.id'], ),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ),
    sa.ForeignKeyConstraint(['store_id'], ['stores.id'], ),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('user_id', 'client_request_id', name='uq_wf_punch_idem')
    )
    op.create_index(op.f('ix_wf_punches_employee_id'), 'wf_punches', ['employee_id'], unique=False)
    op.create_index(op.f('ix_wf_punches_journey_day'), 'wf_punches', ['journey_day'], unique=False)
    op.create_index(op.f('ix_wf_punches_organization_id'), 'wf_punches', ['organization_id'], unique=False)
    op.create_index(op.f('ix_wf_punches_store_id'), 'wf_punches', ['store_id'], unique=False)
    op.create_table('wf_substitutions',
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('store_id', sa.Uuid(), nullable=False),
    sa.Column('day', sa.Date(), nullable=False),
    sa.Column('sector_id', sa.Uuid(), nullable=False),
    sa.Column('start_minute', sa.Integer(), nullable=False),
    sa.Column('end_minute', sa.Integer(), nullable=False),
    sa.Column('substitute_id', sa.Uuid(), nullable=False),
    sa.Column('from_sector_id', sa.Uuid(), nullable=True),
    sa.Column('absent_employee_id', sa.Uuid(), nullable=True),
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('extra_minutes', sa.Integer(), nullable=False),
    sa.Column('accepted', sa.Boolean(), nullable=False),
    sa.Column('note', sa.String(length=300), nullable=True),
    sa.Column('created_by', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('client_request_id', sa.String(length=64), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['absent_employee_id'], ['wf_employees.id'], name='fk_wf_substitutions_absent_employee_id'),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ),
    sa.ForeignKeyConstraint(['from_sector_id'], ['wf_sectors.id'], name='fk_wf_substitutions_from_sector_id'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ),
    sa.ForeignKeyConstraint(['sector_id'], ['wf_sectors.id'], ),
    sa.ForeignKeyConstraint(['store_id'], ['stores.id'], ),
    sa.ForeignKeyConstraint(['substitute_id'], ['wf_employees.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'client_request_id', name='uq_wf_substitution_idem')
    )
    op.create_index(op.f('ix_wf_substitutions_day'), 'wf_substitutions', ['day'], unique=False)
    op.create_index(op.f('ix_wf_substitutions_organization_id'), 'wf_substitutions', ['organization_id'], unique=False)
    op.create_index(op.f('ix_wf_substitutions_store_id'), 'wf_substitutions', ['store_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_wf_substitutions_store_id'), table_name='wf_substitutions')
    op.drop_index(op.f('ix_wf_substitutions_organization_id'), table_name='wf_substitutions')
    op.drop_index(op.f('ix_wf_substitutions_day'), table_name='wf_substitutions')
    op.drop_table('wf_substitutions')
    op.drop_index(op.f('ix_wf_punches_store_id'), table_name='wf_punches')
    op.drop_index(op.f('ix_wf_punches_organization_id'), table_name='wf_punches')
    op.drop_index(op.f('ix_wf_punches_journey_day'), table_name='wf_punches')
    op.drop_index(op.f('ix_wf_punches_employee_id'), table_name='wf_punches')
    op.drop_table('wf_punches')
    op.drop_index(op.f('ix_wf_occurrences_store_id'), table_name='wf_occurrences')
    op.drop_index(op.f('ix_wf_occurrences_organization_id'), table_name='wf_occurrences')
    op.drop_index(op.f('ix_wf_occurrences_employee_id'), table_name='wf_occurrences')
    op.drop_index(op.f('ix_wf_occurrences_day'), table_name='wf_occurrences')
    op.drop_table('wf_occurrences')
