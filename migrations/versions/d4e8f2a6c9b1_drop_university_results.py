"""school_vist: drop university-only tables (supplementary exams, course prerequisites, semester rollover runs).

Production impact: drops three tables and the supplementary_status enum. Their data is deleted:
  * supplementary_attempts  - re-sit registrations and marks (the re-sit's result already lives in enrollment_results)
  * course_prerequisites    - "pass A before B" pairs
  * rollover_runs           - the semester rollover wizard's undo records
No other table points at them, so nothing else changes. A school copy never fills them (school mode hides these
features), so on a school install the tables are empty. Takes a moment; no long lock. Downgrade recreates the tables
EMPTY: the deleted rows do not come back (restore a backup for that).

Revision ID: d4e8f2a6c9b1
Revises: a1b2c3d4e5f6
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "d4e8f2a6c9b1"
down_revision = "a1b2c3d4e5f6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_table("supplementary_attempts")
    sa.Enum(name="supplementary_status").drop(op.get_bind(), checkfirst=True)
    op.drop_index("ix_course_prerequisites_course", table_name="course_prerequisites")
    op.drop_table("course_prerequisites")
    op.drop_index(op.f("ix_rollover_runs_session_id"), table_name="rollover_runs")
    op.drop_table("rollover_runs")


def downgrade() -> None:
    op.create_table(
        "rollover_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=True),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("data", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("undone_by", sa.Uuid(), nullable=True),
        sa.Column("undone_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name=op.f("fk_rollover_runs_created_by_users"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["session_id"], ["academic_sessions.id"], name=op.f("fk_rollover_runs_session_id_academic_sessions"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["undone_by"], ["users.id"], name=op.f("fk_rollover_runs_undone_by_users"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rollover_runs")),
    )
    op.create_index(op.f("ix_rollover_runs_session_id"), "rollover_runs", ["session_id"], unique=False)
    op.create_table(
        "course_prerequisites",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("course_id", sa.Uuid(), nullable=False),
        sa.Column("requires_course_id", sa.Uuid(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["course_id"], ["courses.id"], name=op.f("fk_course_prerequisites_course_id_courses"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["requires_course_id"], ["courses.id"], name=op.f("fk_course_prerequisites_requires_course_id_courses"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name=op.f("fk_course_prerequisites_created_by_users"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_course_prerequisites")),
        sa.UniqueConstraint("course_id", "requires_course_id", name="uq_course_prerequisite_pair"),
        sa.CheckConstraint("course_id <> requires_course_id", name=op.f("ck_course_prerequisites_not_itself")),
    )
    op.create_index("ix_course_prerequisites_course", "course_prerequisites", ["course_id"], unique=False)
    status = sa.Enum("REGISTERED", "MARKED", "PUBLISHED", name="supplementary_status")
    op.create_table(
        "supplementary_attempts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("enrollment_id", sa.Uuid(), sa.ForeignKey("enrollments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("offering_assessment_id", sa.Uuid(), sa.ForeignKey("offering_assessments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", status, nullable=False),
        sa.Column("obtained_marks", sa.Numeric(6, 2), nullable=True),
        sa.Column("absent", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("original_result", sa.JSON(), nullable=False),
        sa.Column("new_result", sa.JSON(), nullable=True),
        sa.Column("registered_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("registered_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("marked_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("second_assessment_id", sa.Uuid(), nullable=True),
        sa.Column("second_obtained_marks", sa.Numeric(6, 2), nullable=True),
        sa.UniqueConstraint("enrollment_id", name="uq_supplementary_attempts_enrollment"),
    )
    op.create_foreign_key("fk_supplementary_second_paper", "supplementary_attempts", "offering_assessments", ["second_assessment_id"], ["id"], ondelete="CASCADE")
