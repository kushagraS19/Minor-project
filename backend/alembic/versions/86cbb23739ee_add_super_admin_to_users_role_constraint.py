"""add super_admin to users role constraint

Revision ID: 86cbb23739ee
Revises: caaf2c87cf13
Create Date: 2026-12-17 01:03:25.528191

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '86cbb23739ee'
down_revision: Union[str, Sequence[str], None] = 'caaf2c87cf13'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.drop_constraint("ck_users_role_valid", "users", type_="check")
    op.create_check_constraint(
        "ck_users_role_valid",
        "users",
        "role IN ('project_manager', 'site_engineer', 'super_admin')",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint("ck_users_role_valid", "users", type_="check")
    op.create_check_constraint(
        "ck_users_role_valid",
        "users",
        "role IN ('project_manager', 'site_engineer')",
    )
