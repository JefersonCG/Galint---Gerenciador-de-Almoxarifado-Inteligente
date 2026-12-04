"""add EAN to inventory items

Revision ID: 2c8e4a6b1d03
Revises: f2b3c4d5e6a7
Create Date: 2026-12-03
"""

from alembic import op


revision = "2c8e4a6b1d03"
down_revision = "f2b3c4d5e6a7"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE itens ADD COLUMN IF NOT EXISTS ean varchar(14)")


def downgrade():
    op.execute("ALTER TABLE itens DROP COLUMN IF EXISTS ean")
