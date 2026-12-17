# school_vist

A separate, independent system for **schools and colleges**: Playgroup to Class 12, Matric and Intermediate boards, O / A Level,
and Intermediate colleges. It started on 17 December 2026 as a copy of the vist_lms university portal (version 2.4.10, all
tests passing) with its School & College module put back. From here on it is developed on its own; nothing is shared with
vist_lms at run time.

## What it has on day one
- **School module** (`app/school`): classes and sections, class teachers and who teaches which subject, the morning roll call,
  homework diary, parent-teacher meetings, exam marks and report cards, promotions, monthly fee vouchers with sibling
  discounts and late fines, and transport.
- **The shared foundation** from vist_lms: sign-in and two-step sign-in, Access control (roles and rights), staff and HR,
  students and parents, fees, challans and payments, attendance, notifications, email and SMS, the admissions chat,
  settings, backups, audit log, the owner console, and the page design system.

## Next steps (each as its own pull request)
1. Take out the university-only parts (outcome-based education, supplementary exams, clinical rotations, the internship
   year, degrees and transcripts, and similar), with tests passing at each step.
2. Make school mode the only mode: school words in menus and pages, and remove the switch.
3. School admissions in the chat: classes and age limits, the parent applies, previous school, leaving certificate.
4. Intermediate board (BISE) registration and results.
5. Deployment: its own containers, databases and deploy job. **There is no deploy yet**: the checks run on every pull request.

## Working on it
Same as vist_lms: Python 3.12, FastAPI, async SQLAlchemy, PostgreSQL, Alembic, Redis, Jinja2. Start from `.env.example`.
Run `pytest` (unit, then integration). Every pull request that changes `app/`, `static/` or `templates/` adds a newer version
at the top of `app/releases.json` and the same version in `app/manual/manual.json`, or has "[no release]" in its title.

`docs/history-from-vist_lms.md` keeps the history of the code this started from.
