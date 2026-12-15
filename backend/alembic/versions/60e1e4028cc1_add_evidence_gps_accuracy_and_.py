"""add evidence gps accuracy and verification timestamp

Revision ID: 60e1e4028cc1
Revises: d7116c8ca8a8
Create Date: 2026-12-15 19:38:25.753621

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '60e1e4028cc1'
down_revision: Union[str, Sequence[str], None] = 'd7116c8ca8a8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('evidences', sa.Column('gps_accuracy_meters', sa.Float(), nullable=True))
    op.add_column('evidences', sa.Column('verified_at', sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(
        'ck_evidences_gps_accuracy_non_negative',
        'evidences',
        'gps_accuracy_meters IS NULL OR gps_accuracy_meters >= 0',
    )
    op.drop_constraint('ck_evidences_location_status_valid', 'evidences', type_='check')
    op.create_check_constraint(
        'ck_evidences_location_status_valid',
        'evidences',
        "location_verification_status IN ('pending', 'verified', 'rejected', 'outside_geofence', 'unverified')",
    )
    op.alter_column(
        'projects',
        'geofence_radius_meters',
        existing_type=sa.Float(),
        existing_nullable=False,
        server_default=sa.text("'100.0'"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.alter_column(
        'projects',
        'geofence_radius_meters',
        existing_type=sa.Float(),
        existing_nullable=False,
        server_default=sa.text("'200.0'"),
    )
    op.drop_constraint('ck_evidences_location_status_valid', 'evidences', type_='check')
    op.create_check_constraint(
        'ck_evidences_location_status_valid',
        'evidences',
        "location_verification_status IN ('pending', 'verified', 'outside_geofence', 'unverified')",
    )
    op.drop_constraint('ck_evidences_gps_accuracy_non_negative', 'evidences', type_='check')
    op.drop_column('evidences', 'verified_at')
    op.drop_column('evidences', 'gps_accuracy_meters')
