"""Each role's menu, grouped as in vist_lms (one group per kind of work, with icons). `mobile` marks the few pages
on the phone's bottom bar (owner's decision, December 2026: a bottom bar on phones, the full menu behind More).
Phases add their pages here."""
from __future__ import annotations

from app.auth.models import Role

STAFF = (Role.ADMIN, Role.PRINCIPAL, Role.CAMPUS_HEAD, Role.ACCOUNTS)
MARKERS = (Role.ADMIN, Role.PRINCIPAL, Role.CAMPUS_HEAD, Role.TEACHER)

# slug, label, path, roles, group ("" = top), icon (templates/_icons.html), on the phone's bottom bar, short label, search words
ITEMS: list[dict] = [
    {"slug": "home", "label": "Home", "href": "/home", "roles": Role.ALL, "group": "", "icon": "dashboard", "mobile": True},
    {"slug": "messages", "label": "Messages", "href": "/messages", "roles": Role.ALL, "group": "", "icon": "megaphone",
     "mobile_for": (Role.PARENT, Role.STUDENT), "keywords": "notices inbox notifications announcements"},
    {"slug": "students", "label": "Students", "href": "/students", "roles": STAFF, "group": "Students", "icon": "students", "mobile": True,
     "keywords": "pupils list search family"},
    {"slug": "admit", "label": "Admit a student", "href": "/students/new", "roles": STAFF, "group": "Students", "icon": "plus", "keywords": "new admission form"},
    {"slug": "upload", "label": "Upload from Excel", "href": "/students/upload", "roles": STAFF, "group": "Students", "icon": "cloud-upload",
     "keywords": "import csv sheet existing"},
    {"slug": "admissions", "label": "Admissions", "href": "/admissions", "roles": STAFF, "group": "Admissions", "icon": "file", "mobile": True,
     "keywords": "inquiry applicants application"},
    {"slug": "merit", "label": "Class 11 merit list", "href": "/admissions/merit", "roles": STAFF, "group": "Admissions", "icon": "graduation-cap",
     "short": "Merit", "keywords": "first year seats ranking"},
    {"slug": "marking", "label": "Test marks", "href": "/admissions/marking", "roles": MARKERS, "group": "Admissions", "icon": "exams",
     "short": "Tests", "keywords": "entry test interview examiner"},
    {"slug": "roll-call", "label": "Roll call", "href": "/attendance", "roles": (Role.ADMIN, Role.PRINCIPAL, Role.CAMPUS_HEAD, Role.TEACHER), "group": "Attendance",
     "icon": "attendance", "mobile_for": (Role.TEACHER,), "short": "Roll call", "keywords": "attendance absent present late leave daily"},
    {"slug": "register", "label": "Registers", "href": "/attendance/register", "roles": (Role.ADMIN, Role.PRINCIPAL, Role.CAMPUS_HEAD, Role.TEACHER), "group": "Attendance",
     "icon": "file", "keywords": "monthly attendance register print"},
    {"slug": "attendance-setup", "label": "Attendance setup", "href": "/attendance/setup", "roles": (Role.ADMIN, Role.PRINCIPAL, Role.CAMPUS_HEAD), "group": "Attendance",
     "icon": "settings", "keywords": "class teacher holidays calendar vacation"},
    {"slug": "exams", "label": "Exams", "href": "/exams", "roles": (Role.ADMIN, Role.PRINCIPAL, Role.CAMPUS_HEAD), "group": "Exams", "icon": "exams",
     "keywords": "term results report cards publish papers grades"},
    {"slug": "exam-marks", "label": "Exam marks", "href": "/exams/marks", "roles": (Role.ADMIN, Role.PRINCIPAL, Role.CAMPUS_HEAD, Role.TEACHER), "group": "Exams",
     "icon": "file", "mobile_for": (Role.TEACHER,), "short": "Exam marks", "keywords": "enter marks subject paper"},
    {"slug": "teaching", "label": "Subject teachers", "href": "/teaching", "roles": (Role.ADMIN, Role.PRINCIPAL, Role.CAMPUS_HEAD), "group": "Exams", "icon": "employees",
     "keywords": "teacher subject section assign"},
    {"slug": "timetable", "label": "Timetable", "href": "/timetable", "roles": Role.ALL, "group": "Classes", "icon": "clock",
     "keywords": "periods week lessons schedule"},
    {"slug": "diary", "label": "Diary", "href": "/diary", "roles": Role.ALL, "group": "Classes", "icon": "programs",
     "mobile_for": (Role.PARENT, Role.STUDENT), "keywords": "homework daily notes"},
    {"slug": "staff", "label": "Staff", "href": "/staff", "roles": (Role.ADMIN, Role.PRINCIPAL, Role.CAMPUS_HEAD, Role.ACCOUNTS), "group": "Staff", "icon": "employees",
     "keywords": "employees teachers sign-in roles password left"},
    {"slug": "staff-attendance", "label": "Staff attendance", "href": "/staff/attendance", "roles": (Role.ADMIN, Role.PRINCIPAL, Role.CAMPUS_HEAD, Role.ACCOUNTS), "group": "Staff", "icon": "attendance",
     "keywords": "staff absent late leave daily"},
    {"slug": "staff-register", "label": "Staff register", "href": "/staff/register", "roles": (Role.ADMIN, Role.PRINCIPAL, Role.CAMPUS_HEAD, Role.ACCOUNTS), "group": "Staff", "icon": "file",
     "keywords": "staff monthly attendance print"},
    {"slug": "payroll", "label": "Payroll", "href": "/payroll", "roles": (Role.ADMIN, Role.ACCOUNTS), "group": "Staff", "icon": "payroll",
     "keywords": "salary pay sheet slips month"},
    {"slug": "salaries", "label": "Salaries", "href": "/payroll/salaries", "roles": (Role.ADMIN, Role.ACCOUNTS), "group": "Staff", "icon": "fees",
     "keywords": "basic allowances tax eobi provident fund"},
    {"slug": "advances", "label": "Advances", "href": "/payroll/advances", "roles": (Role.ADMIN, Role.ACCOUNTS), "group": "Staff", "icon": "fees",
     "keywords": "loan advance instalment"},
    {"slug": "my-pay", "label": "My pay slips", "href": "/my-pay", "roles": (Role.ADMIN, Role.PRINCIPAL, Role.CAMPUS_HEAD, Role.ACCOUNTS, Role.TEACHER),
     "group": "Staff", "icon": "payroll", "keywords": "my salary slip"},
    {"slug": "pay", "label": "Take a payment", "href": "/fees/pay", "roles": (Role.ADMIN, Role.ACCOUNTS), "group": "Fees", "icon": "fees",
     "mobile_for": (Role.ACCOUNTS,), "short": "Pay", "keywords": "receive cash bank receipt counter"},
    {"slug": "challans", "label": "Challans", "href": "/fees/challans", "roles": STAFF, "group": "Fees", "icon": "printer",
     "keywords": "voucher monthly fee print bank arrears"},
    {"slug": "received", "label": "Fees received", "href": "/fees/payments", "roles": STAFF, "group": "Fees", "icon": "file",
     "keywords": "cash book daily collection receipts"},
    {"slug": "defaulters", "label": "Not paid", "href": "/fees/defaulters", "roles": STAFF, "group": "Fees", "icon": "clock",
     "keywords": "defaulters late unpaid arrears"},
    {"slug": "fee-setup", "label": "Fee setup", "href": "/fees/setup", "roles": (Role.ADMIN, Role.ACCOUNTS, Role.PRINCIPAL), "group": "Fees",
     "icon": "settings", "keywords": "tuition amounts discount sibling fine challan bank"},
    {"slug": "admission-settings", "label": "Admission settings", "href": "/admissions/settings", "roles": (Role.ADMIN,), "group": "School",
     "icon": "settings", "keywords": "test totals examiners seats"},
    {"slug": "setup", "label": "School setup", "href": "/admin/setup", "roles": (Role.ADMIN,), "group": "School", "icon": "programs",
     "keywords": "campuses sessions classes subjects sections logo colour color theme brand"},
    {"slug": "audit", "label": "Audit log", "href": "/admin/audit", "roles": (Role.ADMIN,), "group": "School", "icon": "shield",
     "keywords": "history who changed sign-ins"},
    {"slug": "two-step", "label": "Two-step sign-in", "href": "/account/two-step", "roles": (Role.ADMIN,), "group": "My account", "icon": "key",
     "keywords": "authenticator code"},
]


def menu_for(roles: list[str]) -> list[dict]:
    """The items this person sees, in order, each marked for the phone's bottom bar or not."""
    mine = set(roles)
    out = []
    for it in ITEMS:
        if not mine & set(it["roles"]):
            continue
        mobile = it.get("mobile", False) and bool(mine & set(it["roles"])) or bool(mine & set(it.get("mobile_for", ())))
        out.append({**it, "mobile": mobile})
    return out


def groups(items: list[dict]) -> list[tuple[str, list[dict]]]:
    out: list[tuple[str, list[dict]]] = []
    for it in items:
        if out and out[-1][0] == it["group"]:
            out[-1][1].append(it)
        else:
            out.append((it["group"], [it]))
    return out


def portal_label(roles: list[str]) -> str:
    """The word under the school's name in the menu: the person's main role."""
    for r in (Role.ADMIN, Role.PRINCIPAL, Role.CAMPUS_HEAD, Role.ACCOUNTS, Role.TEACHER, Role.PARENT, Role.STUDENT):
        if r in roles:
            return Role.LABELS.get(r, r)
    return ""
