# school_vist 4

A school and college system for Pakistan, sold to many schools as a service: one portal, database and backup per school,
managed from one owner console. Rebuilt from scratch in December 2026 for schools (Playgroup to Matric), Intermediate
colleges (FSc, FA, ICS, I.Com) and O / A Level schools. The plan, the data model and the build order are in the planning
document ("School system: plan from scratch"). The code before the rebuild (school_vist 3, a copy of the vist_lms
university portal) is kept on the branch `claude/v3-final`.

## Build order
| Phase | What it builds |
| --- | --- |
| 0. Foundation | Sign-in, roles, the new look (0a); two-step sign-in, audit log (0b); school setup: school, campuses, sessions, classes, groups, subjects, sections (0c); owner console link, backups (0d) |
| 1. Students and admissions | Families, students, admission form, test, interview, Class 11 merit list |
| 2. Fees | Fee heads and rates per campus, monthly family vouchers, discounts, fines, counter and bank challan payments |
| 3. Daily school | Roll call, absent SMS, timetable, substitutes, diary and homework |
| 4. Exams and results | Marks, report cards, promotion, board registration and results, Cambridge results |
| 5. Staff and payroll | Staff records, leave, salary, payroll, payslips |
| 6. Communication and reports | SMS / WhatsApp, announcements, PTM, the principal's dashboard, printable lists |

## Decisions (from the owner)
- Sign-in: staff with their employee code, parents with their mobile number, students with their admission number.
- Two-step sign-in is required for school admins only.
- Campuses in version 1: sections, students, staff and fee rates belong to a campus; a campus head sees only their campus.
- Each school chooses its session dates and types its own class names at setup.
- English first (every word kept in one place for Urdu later); a web app installed from the browser.
- Payments: cash at the counter and bank challan. Students' own sign-in: each school decides. Schools pay a fixed price per plan.

## Working on it
Python 3.12, FastAPI, async SQLAlchemy, PostgreSQL, Alembic, Redis, Jinja2 pages with one script per page (no inline
scripts). Local: `docker compose up -d`, copy `.env.example` to `.env`, `alembic upgrade head`, `uvicorn app.main:app --reload`.
Tests: `APP_ENV=test pytest` against a test database (they empty it). Every pull request that changes `app/`, `static/` or
`templates/` adds a newer version at the top of `app/releases.json`, or has "[no release]" in its title.

## Deployment (the AMS School demo)
Every push to `main` that passes the checks and the deploy rehearsal updates the AMS School demo on the VPS through
`scripts/server/school_site.sh`, completely apart from vist_lms (`/opt/school-vist`, `/opt/school-sites/ams/`, its own
PostgreSQL and Redis, nginx site `school-ams`). Each update backs the database up first and puts the previous version
back by itself if the new one is not healthy. Repository secrets: `VPS_HOST`, `VPS_USER`, `VPS_SSH_KEY`,
`SCHOOL_ADMIN_PASSWORD`.

The first deploy of school_vist 4 rebuilds the demo once: its old database and files are moved aside on the server
(`pgdata-v3-<time>`, `var/storage-v3-<time>`, plus a backup), not deleted. The script refuses to do this to a site that is
not a demo.
