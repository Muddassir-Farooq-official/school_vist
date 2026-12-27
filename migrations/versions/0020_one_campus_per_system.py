"""One campus per system (owner's decision, December 2026): each campus gets its own school_vist, so campuses go.

Production impact:
- A school whose records use more than one campus is REFUSED: the migration stops before changing anything and says
  which campuses are in use (their records must not be merged by accident). Such a site needs one system per campus.
- A school with one campus (or none) keeps every record. Its campus's address and phone go into the school's details
  where those are empty; notices sent "to a campus" become notices to the whole school; each Campus head becomes a
  Principal (or keeps the Principal role they already had).
- Then the campus_id column goes from 9 tables (sections, students, applicants, admission seats, fee amounts,
  challans, payments, staff records, roles) and the campuses table is dropped. Sections, fee amounts and Class 11 seats
  are unique per session and class (or group) instead of per campus. Well under a minute even for a large school.
- Downgrade: puts back one campus, "Main campus", holding every record (campus heads are not put back).

Revision ID: 0020
Revises: 0019
"""
import uuid

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = '0020'
down_revision = '0019'
branch_labels = None
depends_on = None

USES = ("sections", "students", "applicants", "admission_seats", "fee_amounts", "fee_challans", "fee_payments")


def upgrade() -> None:
    conn = op.get_bind()
    used = set()
    for t in USES:
        used |= {r[0] for r in conn.execute(sa.text(f"SELECT DISTINCT campus_id FROM {t}"))}
    if len(used) > 1:
        names = [r[0] for r in conn.execute(sa.text("SELECT name FROM campuses WHERE id = ANY(:ids) ORDER BY position, name"), {"ids": list(used)})]
        raise RuntimeError("This school's records use more than one campus (" + ", ".join(names) + "). school_vist now runs one system per "
                           "campus, and records of different campuses are never merged by accident. Nothing was changed.")
    if used:
        cp = conn.execute(sa.text("SELECT address, phone FROM campuses WHERE id = :id"), {"id": list(used)[0]}).first()
        if cp is not None:
            conn.execute(sa.text("UPDATE school SET address = :a WHERE address = '' AND :a <> ''"), {"a": cp[0] or ""})
            conn.execute(sa.text("UPDATE school SET phone = :p WHERE phone = '' AND :p <> ''"), {"p": cp[1] or ""})
    conn.execute(sa.text("UPDATE notices SET audience = 'SCHOOL', target_id = NULL WHERE audience = 'CAMPUS'"))
    conn.execute(sa.text("DELETE FROM user_roles r WHERE r.role = 'CAMPUS_HEAD' AND EXISTS "
                         "(SELECT 1 FROM user_roles p WHERE p.user_id = r.user_id AND p.role = 'PRINCIPAL')"))
    conn.execute(sa.text("UPDATE user_roles SET role = 'PRINCIPAL' WHERE role = 'CAMPUS_HEAD'"))
    conn.execute(sa.text("UPDATE users SET token_version = token_version + 1 WHERE id IN (SELECT user_id FROM user_roles WHERE role = 'PRINCIPAL')"))

    op.drop_constraint(op.f('ck_notices_audience'), 'notices', type_='check')
    op.create_check_constraint('audience', 'notices', "audience IN ('SCHOOL', 'CLASS', 'SECTION', 'FAMILY')")
    op.drop_constraint(op.f('uq_admission_seats_place'), 'admission_seats', type_='unique')
    op.create_unique_constraint('uq_admission_seats_place', 'admission_seats', ['session_id', 'group_id'])
    op.drop_constraint(op.f('fk_admission_seats_campus_id_campuses'), 'admission_seats', type_='foreignkey')
    op.drop_column('admission_seats', 'campus_id')
    op.drop_index(op.f('ix_applicants_campus_id'), table_name='applicants')
    op.drop_constraint(op.f('fk_applicants_campus_id_campuses'), 'applicants', type_='foreignkey')
    op.drop_column('applicants', 'campus_id')
    op.drop_constraint(op.f('uq_fee_amounts_place'), 'fee_amounts', type_='unique')
    op.create_unique_constraint('uq_fee_amounts_place', 'fee_amounts', ['session_id', 'class_id', 'head_id'])
    op.drop_constraint(op.f('fk_fee_amounts_campus_id_campuses'), 'fee_amounts', type_='foreignkey')
    op.drop_column('fee_amounts', 'campus_id')
    op.drop_index(op.f('ix_fee_challans_campus_id'), table_name='fee_challans')
    op.drop_constraint(op.f('fk_fee_challans_campus_id_campuses'), 'fee_challans', type_='foreignkey')
    op.drop_column('fee_challans', 'campus_id')
    op.drop_constraint(op.f('fk_fee_payments_campus_id_campuses'), 'fee_payments', type_='foreignkey')
    op.drop_column('fee_payments', 'campus_id')
    op.drop_index(op.f('ix_sections_campus_id'), table_name='sections')
    op.drop_constraint(op.f('uq_sections_place'), 'sections', type_='unique')
    op.create_unique_constraint('uq_sections_place', 'sections', ['session_id', 'class_id', 'group_id', 'letter'], postgresql_nulls_not_distinct=True)
    op.drop_constraint(op.f('fk_sections_campus_id_campuses'), 'sections', type_='foreignkey')
    op.drop_column('sections', 'campus_id')
    op.drop_constraint(op.f('fk_staff_profiles_campus_id_campuses'), 'staff_profiles', type_='foreignkey')
    op.drop_column('staff_profiles', 'campus_id')
    op.drop_index(op.f('ix_students_campus_id'), table_name='students')
    op.drop_constraint(op.f('fk_students_campus_id_campuses'), 'students', type_='foreignkey')
    op.drop_column('students', 'campus_id')
    op.drop_constraint(op.f('fk_user_roles_campus_id_campuses'), 'user_roles', type_='foreignkey')
    op.drop_column('user_roles', 'campus_id')
    op.drop_table('campuses')


def downgrade() -> None:
    op.create_table('campuses',
    sa.Column('name', sa.VARCHAR(length=100), autoincrement=False, nullable=False),
    sa.Column('address', sa.VARCHAR(length=250), autoincrement=False, nullable=False),
    sa.Column('phone', sa.VARCHAR(length=40), autoincrement=False, nullable=False),
    sa.Column('is_active', sa.BOOLEAN(), autoincrement=False, nullable=False),
    sa.Column('position', sa.INTEGER(), autoincrement=False, nullable=False),
    sa.Column('id', sa.UUID(), autoincrement=False, nullable=False),
    sa.Column('created_at', postgresql.TIMESTAMP(timezone=True), server_default=sa.text('now()'), autoincrement=False, nullable=False),
    sa.Column('updated_at', postgresql.TIMESTAMP(timezone=True), server_default=sa.text('now()'), autoincrement=False, nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_campuses')),
    sa.UniqueConstraint('name', name=op.f('uq_campuses_name'))
    )
    main = str(uuid.uuid4())
    op.get_bind().execute(sa.text("INSERT INTO campuses (id, name, address, phone, is_active, position) "
                                  "SELECT :id, 'Main campus', COALESCE((SELECT address FROM school LIMIT 1), ''), "
                                  "COALESCE((SELECT phone FROM school LIMIT 1), ''), true, 0"), {"id": main})

    def back(table: str, *, required: bool, ondelete: str, index: bool = False) -> None:
        op.add_column(table, sa.Column('campus_id', sa.UUID(), nullable=True))
        if required:
            op.get_bind().execute(sa.text(f"UPDATE {table} SET campus_id = :id"), {"id": main})
            op.alter_column(table, 'campus_id', nullable=False)
        op.create_foreign_key(op.f(f'fk_{table}_campus_id_campuses'), table, 'campuses', ['campus_id'], ['id'], ondelete=ondelete)
        if index:
            op.create_index(op.f(f'ix_{table}_campus_id'), table, ['campus_id'], unique=False)

    back('user_roles', required=False, ondelete='SET NULL')
    back('students', required=True, ondelete='RESTRICT', index=True)
    back('staff_profiles', required=False, ondelete='SET NULL')
    back('sections', required=True, ondelete='RESTRICT', index=True)
    op.drop_constraint('uq_sections_place', 'sections', type_='unique')
    op.create_unique_constraint(op.f('uq_sections_place'), 'sections', ['session_id', 'campus_id', 'class_id', 'group_id', 'letter'], postgresql_nulls_not_distinct=True)
    back('fee_payments', required=True, ondelete='RESTRICT')
    back('fee_challans', required=True, ondelete='RESTRICT', index=True)
    back('fee_amounts', required=True, ondelete='CASCADE')
    op.drop_constraint('uq_fee_amounts_place', 'fee_amounts', type_='unique')
    op.create_unique_constraint(op.f('uq_fee_amounts_place'), 'fee_amounts', ['session_id', 'class_id', 'campus_id', 'head_id'])
    back('applicants', required=True, ondelete='RESTRICT', index=True)
    back('admission_seats', required=True, ondelete='CASCADE')
    op.drop_constraint('uq_admission_seats_place', 'admission_seats', type_='unique')
    op.create_unique_constraint(op.f('uq_admission_seats_place'), 'admission_seats', ['session_id', 'campus_id', 'group_id'])
    op.drop_constraint(op.f('ck_notices_audience'), 'notices', type_='check')
    op.create_check_constraint('audience', 'notices', "audience IN ('SCHOOL', 'CAMPUS', 'CLASS', 'SECTION', 'FAMILY')")
