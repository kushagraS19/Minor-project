"""add delay_assessments check constraints

Revision ID: a002adc5bf7d
Revises: d8646fe89f84
Create Date: 2026-12-15 00:59:55.132373

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a002adc5bf7d'
down_revision: Union[str, Sequence[str], None] = 'd8646fe89f84'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_check_constraint(
        'ck_delay_assessments_status_valid',
        'delay_assessments',
        "status IN ('on_track', 'at_risk', 'delayed', 'not_yet_due')",
    )
    op.create_check_constraint(
        'ck_delay_assessments_variance_days_non_negative',
        'delay_assessments',
        'variance_days >= 0',
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(
        'ck_delay_assessments_variance_days_non_negative',
        'delay_assessments',
        type_='check',
    )
    op.drop_constraint(
        'ck_delay_assessments_status_valid',
        'delay_assessments',
        type_='check',
    )
