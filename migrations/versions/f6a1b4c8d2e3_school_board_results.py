"""School: BISE / FBISE board results for classes 9 to 12.

Production impact: creates one new, empty table (school_board_results). Nothing existing changes; instant.

Revision ID: f6a1b4c8d2e3
Revises: e5f9a3b7c2d1
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "f6a1b4c8d2e3"
down_revision = "e5f9a3b7c2d1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "school_board_results",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("student_id", sa.Uuid(), sa.ForeignKey("students.id", ondelete="CASCADE"), nullable=False),
        sa.Column("exam", sa.String(8), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("board", sa.String(80), nullable=False, server_default=""),
        sa.Column("board_roll_no", sa.String(30), nullable=False, server_default=""),
        sa.Column("subjects", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("total_obtained", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_max", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("percentage", sa.Numeric(5, 2), nullable=False, server_default="0"),
        sa.Column("grade", sa.String(4), nullable=False, server_default=""),
        sa.Column("status", sa.String(8), nullable=False, server_default="PASS"),
        sa.Column("remarks", sa.String(200), nullable=False, server_default=""),
        sa.Column("source", sa.String(8), nullable=False, server_default="MANUAL"),
        sa.Column("entered_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("student_id", "exam", "year", name="uq_school_board_results_student_exam_year"),
    )
    op.create_index("ix_school_board_results_student_id", "school_board_results", ["student_id"])
    op.create_index("ix_school_board_results_exam", "school_board_results", ["exam"])
    op.create_index("ix_school_board_results_year", "school_board_results", ["year"])


def downgrade() -> None:
    op.drop_table("school_board_results")
