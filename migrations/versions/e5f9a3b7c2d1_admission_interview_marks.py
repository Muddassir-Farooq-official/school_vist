"""Admissions: interview marks (the Class 11 merit counts them).

Production impact: adds one empty, nullable column to admission_bot_applications. No data changes; instant.

Revision ID: e5f9a3b7c2d1
Revises: d4e8f2a6c9b1
"""
import sqlalchemy as sa
from alembic import op

revision = "e5f9a3b7c2d1"
down_revision = "d4e8f2a6c9b1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("admission_bot_applications", sa.Column("interview_score", sa.Float(), nullable=True))


def downgrade() -> None:
    op.drop_column("admission_bot_applications", "interview_score")
