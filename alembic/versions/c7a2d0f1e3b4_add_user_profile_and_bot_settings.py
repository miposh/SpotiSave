"""add user profile fields and bot settings

Revision ID: c7a2d0f1e3b4
Revises: b20e5643d3bd
Create Date: 2026-12-20 22:30:00.000000

"""

from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c7a2d0f1e3b4"
down_revision: Union[str, None] = "b20e5643d3bd"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE users
            ADD COLUMN first_name VARCHAR(128),
            ADD COLUMN username VARCHAR(64);
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_users_username ON users(username);
    """)
    op.execute("""
        CREATE TABLE IF NOT EXISTS bot_settings(
            key VARCHAR(100) PRIMARY KEY,
            value TEXT NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
    """)


def downgrade() -> None:
    op.execute("""DROP TABLE IF EXISTS bot_settings;""")
    op.execute("""DROP INDEX IF EXISTS idx_users_username;""")
    op.execute("""
        ALTER TABLE users
            DROP COLUMN IF EXISTS first_name,
            DROP COLUMN IF EXISTS username;
    """)
