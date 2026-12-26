"""The sample school for demo sites fills every part: setup, students, admissions, fees with a challan every month and
payments, and leaving with certificates. Run twice, it adds nothing the second time."""
from __future__ import annotations

from datetime import date

from sqlalchemy import func, select


async def test_sample_school_fills_every_module(monkeypatch, tmp_path, capsys):
    import scripts.seed_demo as seed
    from app.core.config import settings
    from app.core.db import SessionLocal
    from app.fees.models import Challan, FeeAmount, Payment
    from app.students.models import Certificate, Status, Student

    monkeypatch.setattr(settings, "storage_local_path", str(tmp_path))
    monkeypatch.setattr(settings, "demo_site", True)
    import app.students.router as sr
    monkeypatch.setattr(sr, "today", lambda: date(2026, 12, 26))      # the sample runs up to "today"; fix it for the test
    assert await seed.main() == 0
    out = capsys.readouterr().out
    assert "Sample fees: 15 classes x 2 campuses of fees, 944 monthly challans over 9 months" in out
    async with SessionLocal() as s:
        assert (await s.execute(select(func.count()).select_from(FeeAmount))).scalar_one() > 100
        statuses = dict((await s.execute(select(Challan.status, func.count()).group_by(Challan.status))).all())
        assert statuses.get("PAID", 0) > 700 and statuses.get("CARRIED", 0) > 50 and statuses.get("OPEN", 0) > 10 and statuses.get("PART", 0) > 0
        late = (await s.execute(select(func.count()).select_from(Challan).where(Challan.status.in_(("OPEN", "PART")), Challan.due_on < date(2026, 12, 26)))).scalar_one()
        assert late > 10
        assert (await s.execute(select(func.count()).select_from(Payment).where(Payment.paid_on == date(2026, 12, 26)))).scalar_one() > 0
        assert (await s.execute(select(func.count()).select_from(Payment).where(Payment.fine > 0))).scalar_one() > 0
        assert (await s.execute(select(func.count()).select_from(Certificate))).scalar_one() == 3
        assert (await s.execute(select(func.count()).select_from(Student).where(Student.status != Status.ACTIVE))).scalar_one() == 3
    assert await seed.main() == 0
    again = capsys.readouterr().out
    assert "fees were already set up" in again and "certificates were already there" in again


async def test_sample_fills_a_demo_that_has_only_the_school_name(client, make_user, monkeypatch, tmp_path, capsys):
    """The AMS demo had a school name saved but no campuses or session: the sample used to stop there and add nothing."""
    import scripts.seed_demo as seed
    from app.core.config import settings
    from app.core.db import SessionLocal
    from app.school.models import School
    from app.students.models import Student

    monkeypatch.setattr(settings, "storage_local_path", str(tmp_path))
    monkeypatch.setattr(settings, "demo_site", True)
    import app.students.router as sr
    monkeypatch.setattr(sr, "today", lambda: date(2026, 12, 26))
    async with SessionLocal() as s:
        s.add(School(id=1, name="AMS School"))
        await s.commit()
    assert await seed.main() == 0
    out = capsys.readouterr().out
    assert "Sample school: added 2 campuses, session 2026-27, 15 classes with their subjects, sections for 2026-27." in out
    assert "Sample students: 106 students in 40 families." in out and "944 monthly challans" in out
    async with SessionLocal() as s:
        assert (await s.execute(select(func.count()).select_from(Student))).scalar_one() == 106
        assert (await s.get(School, 1)).name == "AMS School"                 # their own school name is kept
