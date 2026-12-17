"""Remove university-only modules: outcome-based education, clinical rotations, the internship year, graduation and alumni

school_vist is for schools and colleges. This drops the tables of app/obe, app/clinical, app/internship and app/alumni
(all removed from the code), the Clinical supervisor and Alumnus roles, and the rights only those modules used. Roles,
rights and their links go with ON DELETE CASCADE. Downgrade re-creates the tables empty by re-running the migrations
that first made them; the roles and rights come back from scripts/seed_permissions.py on the next deploy.

Revision ID: a1b2c3d4e5f6
Revises: e5f6a7b8c9d2
Create Date: 2026-12-17
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import sqlalchemy as sa
from alembic import op

revision = "a1b2c3d4e5f6"
down_revision = "e5f6a7b8c9d2"
branch_labels = None
depends_on = None

# children before parents
TABLES = ["obe_item_marks", "obe_items", "obe_course_files", "obe_clo_plos", "obe_clos", "obe_program_settings", "obe_plos",
          "intern_evaluations", "intern_leaves", "intern_duty_logs", "intern_placements", "internships",
          "clinical_log_entries", "clinical_skills", "clinical_attendance", "clinical_rotations", "clinical_group_members",
          "clinical_groups", "clinical_supervisors", "clinical_units", "clinical_sites",
          "alumni_survey_responses", "alumni_surveys", "alumni_profiles", "document_issues", "graduation_entries", "graduation_lists"]
ROLES = ("CLINICAL_SUPERVISOR", "ALUMNUS")
RIGHTS = ("clinical.manage", "clinical.supervise", "alumni.manage", "alumni.self", "documents.issue")
# the migrations that made these tables, oldest first (downgrade re-runs them)
MADE_BY = ["8f4986730b29_obe.py", "3abf9c1a9bdb_clinical_rotations.py", "866e27fa4edc_alumni.py", "a265f142bc46_internship.py"]


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    for t in TABLES:
        if insp.has_table(t):
            op.drop_table(t)
    roles = ", ".join(f"'{r}'" for r in ROLES)
    rights = ", ".join(f"'{r}'" for r in RIGHTS)
    op.execute(f"DELETE FROM roles WHERE code IN ({roles})")
    op.execute(f"DELETE FROM permissions WHERE code IN ({rights})")
    if insp.has_table("user_access_overrides"):
        op.execute(f"DELETE FROM user_access_overrides WHERE permission_code IN ({rights})")


def _old(name: str):
    path = Path(__file__).with_name(name)
    spec = importlib.util.spec_from_file_location(f"_old_{path.stem}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def downgrade() -> None:
    for name in MADE_BY:
        _old(name).upgrade()
