"""add manager approval fields to progress_records

Revision ID: c737d3e21c5b
Revises: 504921d68f33
Create Date: 2026-12-16 19:19:06.802752

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c737d3e21c5b'
down_revision: Union[str, Sequence[str], None] = '504921d68f33'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('progress_records', sa.Column('approval_status', sa.String(length=30), server_default='pending_approval', nullable=False))
    op.add_column('progress_records', sa.Column('reviewed_by_id', sa.Integer(), nullable=True))
    op.add_column('progress_records', sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('progress_records', sa.Column('approved_progress_percentage', sa.Float(), nullable=True))
    op.create_index(op.f('ix_progress_records_approval_status'), 'progress_records', ['approval_status'], unique=False)
    op.create_index(op.f('ix_progress_records_reviewed_by_id'), 'progress_records', ['reviewed_by_id'], unique=False)
    op.create_foreign_key(
        'fk_progress_records_reviewed_by',
        'progress_records',
        'users',
        ['reviewed_by_id'],
        ['id'],
        ondelete='SET NULL',
    )
    op.create_check_constraint(
        'ck_progress_records_approval_status_valid',
        'progress_records',
        "approval_status IN ('pending_approval', 'approved', 'corrected', 'rejected')",
    )
    op.create_check_constraint(
        'ck_progress_records_approved_pct_range',
        'progress_records',
        'approved_progress_percentage IS NULL OR (approved_progress_percentage >= 0 AND approved_progress_percentage <= 100)',
    )
    op.execute(
        """
        UPDATE progress_records
        SET approval_status = 'approved',
            approved_progress_percentage = progress_percentage,
            reviewed_by_id = recorded_by_id,
            reviewed_at = recorded_at
        WHERE source = 'manual_confirmation'
        """
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint('ck_progress_records_approved_pct_range', 'progress_records', type_='check')
    op.drop_constraint('ck_progress_records_approval_status_valid', 'progress_records', type_='check')
    op.drop_constraint('fk_progress_records_reviewed_by', 'progress_records', type_='foreignkey')
    op.drop_index(op.f('ix_progress_records_reviewed_by_id'), table_name='progress_records')
    op.drop_index(op.f('ix_progress_records_approval_status'), table_name='progress_records')
    op.drop_column('progress_records', 'approved_progress_percentage')
    op.drop_column('progress_records', 'reviewed_at')
    op.drop_column('progress_records', 'reviewed_by_id')
    op.drop_column('progress_records', 'approval_status')
