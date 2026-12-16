"""add schedule versioning and baseline links

Revision ID: caaf2c87cf13
Revises: c737d3e21c5b
Create Date: 2026-12-16 19:52:32.192412

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'caaf2c87cf13'
down_revision: Union[str, Sequence[str], None] = 'c737d3e21c5b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('delay_assessments', sa.Column('schedule_version_id', sa.Integer(), nullable=True))
    op.create_index(op.f('ix_delay_assessments_schedule_version_id'), 'delay_assessments', ['schedule_version_id'], unique=False)
    op.create_foreign_key(
        'fk_delay_assessments_schedule_version',
        'delay_assessments',
        'schedule_uploads',
        ['schedule_version_id'],
        ['id'],
        ondelete='SET NULL',
    )

    op.add_column('progress_records', sa.Column('schedule_version_id', sa.Integer(), nullable=True))
    op.create_index(op.f('ix_progress_records_schedule_version_id'), 'progress_records', ['schedule_version_id'], unique=False)
    op.create_foreign_key(
        'fk_progress_records_schedule_version',
        'progress_records',
        'schedule_uploads',
        ['schedule_version_id'],
        ['id'],
        ondelete='SET NULL',
    )

    op.add_column('schedule_uploads', sa.Column('version_number', sa.Integer(), server_default='1', nullable=False))
    op.add_column('schedule_uploads', sa.Column('is_current_baseline', sa.Boolean(), server_default='false', nullable=False))
    op.add_column('schedule_uploads', sa.Column('superseded_at', sa.DateTime(timezone=True), nullable=True))

    # Backfill sequential per-project version_number and active baseline flag before creating unique constraints
    op.execute(
        """
        WITH numbered AS (
            SELECT id, ROW_NUMBER() OVER (PARTITION BY project_id ORDER BY created_at ASC, id ASC) AS rn
            FROM schedule_uploads
        )
        UPDATE schedule_uploads su
        SET version_number = numbered.rn
        FROM numbered
        WHERE su.id = numbered.id
        """
    )
    op.execute(
        """
        WITH latest_approved AS (
            SELECT DISTINCT ON (project_id) id
            FROM schedule_uploads
            WHERE status = 'approved'
            ORDER BY project_id, COALESCE(approved_at, created_at) DESC, id DESC
        )
        UPDATE schedule_uploads su
        SET is_current_baseline = true
        FROM latest_approved la
        WHERE su.id = la.id
        """
    )

    op.create_index(op.f('ix_schedule_uploads_is_current_baseline'), 'schedule_uploads', ['is_current_baseline'], unique=False)
    op.create_index(
        'uq_schedule_uploads_current_baseline',
        'schedule_uploads',
        ['project_id'],
        unique=True,
        postgresql_where=sa.text('is_current_baseline = true'),
    )
    op.create_unique_constraint('uq_schedule_uploads_project_version', 'schedule_uploads', ['project_id', 'version_number'])
    op.create_check_constraint(
        'ck_schedule_uploads_version_positive',
        'schedule_uploads',
        'version_number >= 1',
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint('ck_schedule_uploads_version_positive', 'schedule_uploads', type_='check')
    op.drop_constraint('uq_schedule_uploads_project_version', 'schedule_uploads', type_='unique')
    op.drop_index('uq_schedule_uploads_current_baseline', table_name='schedule_uploads', postgresql_where=sa.text('is_current_baseline = true'))
    op.drop_index(op.f('ix_schedule_uploads_is_current_baseline'), table_name='schedule_uploads')
    op.drop_column('schedule_uploads', 'superseded_at')
    op.drop_column('schedule_uploads', 'is_current_baseline')
    op.drop_column('schedule_uploads', 'version_number')
    op.drop_constraint('fk_progress_records_schedule_version', 'progress_records', type_='foreignkey')
    op.drop_index(op.f('ix_progress_records_schedule_version_id'), table_name='progress_records')
    op.drop_column('progress_records', 'schedule_version_id')
    op.drop_constraint('fk_delay_assessments_schedule_version', 'delay_assessments', type_='foreignkey')
    op.drop_index(op.f('ix_delay_assessments_schedule_version_id'), table_name='delay_assessments')
    op.drop_column('delay_assessments', 'schedule_version_id')
