"""Each role's menu, grouped as in vist_lms (Students, Teaching & exams, Communication, Fees & accounts, HR & payroll,
Store & assets, Reports, Other offices, System). A `hub` page is opened from a button on its main page: it stays out of
the menu (shown only while open) but the menu's search finds it, as in vist_lms. Grouped (one group per kind of work, with icons). `mobile` marks the few pages
on the phone's bottom bar (owner's decision, December 2026: a bottom bar on phones, the full menu behind More).
Phases add their pages here."""
from __future__ import annotations

from app.auth.models import Role

STAFF = (Role.ADMIN, Role.PRINCIPAL, Role.ACCOUNTS)
MARKERS = (Role.ADMIN, Role.PRINCIPAL, Role.TEACHER)

# slug, label, path, roles, group ("" = top), icon (templates/_icons.html), on the phone's bottom bar, short label, search words
ITEMS: list[dict] = [
    {"slug": "home", "label": "Home", "href": "/home", "roles": Role.ALL, "group": "", "icon": "dashboard", "mobile": True},
    {"slug": "messages", "label": "Messages", "href": "/messages", "roles": Role.ALL, "group": "", "icon": "megaphone",
     "mobile_for": (Role.PARENT, Role.STUDENT), "keywords": "notices inbox notifications announcements"},
    {"slug": "students", "label": "Students", "href": "/students", "roles": STAFF, "group": "Students", "icon": "students", "mobile": True,
     "keywords": "pupils list search family"},
    {"slug": "admit", "label": "Admit a student", "href": "/students/new", "roles": STAFF, "group": "Students", "icon": "plus", "hub": True, "keywords": "new admission form add student"},
    {"slug": "upload", "label": "Upload from Excel", "href": "/students/upload", "roles": STAFF, "group": "Students", "icon": "cloud-upload", "hub": True,
     "keywords": "import csv sheet existing"},
    {"slug": "admissions", "label": "Admissions", "href": "/admissions", "roles": STAFF, "group": "Students", "icon": "file", "mobile": True,
     "keywords": "inquiry applicants application"},
    {"slug": "merit", "label": "Class 11 merit list", "href": "/admissions/merit", "roles": STAFF, "group": "Students", "icon": "graduation-cap",
     "short": "Merit", "keywords": "first year seats ranking"},
    {"slug": "marking", "label": "Test marks", "href": "/admissions/marking", "roles": MARKERS, "group": "Students", "icon": "exams",
     "short": "Tests", "keywords": "entry test interview examiner"},
    {"slug": "subjects", "label": "Subjects", "href": "/subjects", "roles": (Role.ADMIN, Role.PRINCIPAL), "group": "Teaching & exams", "icon": "graduation-cap",
     "keywords": "courses curriculum catalog codes subject teachers offerings marks teacher performance"},
    {"slug": "timetable", "label": "Timetable", "href": "/timetable", "roles": Role.ALL, "group": "Teaching & exams", "icon": "clock",
     "keywords": "periods week lessons schedule generate automatic make publish free teachers clashes side by side"},
    {"slug": "roll-call", "label": "Attendance", "href": "/attendance", "roles": (Role.ADMIN, Role.PRINCIPAL, Role.TEACHER), "group": "Teaching & exams",
     "icon": "attendance", "mobile_for": (Role.TEACHER,), "short": "Attendance",
     "keywords": "roll call absent present late leave daily register monthly print corrections lock holidays vacation class teacher punctuality needs attention"},
    {"slug": "exams", "label": "Exams", "href": "/exams", "roles": (Role.ADMIN, Role.PRINCIPAL), "group": "Teaching & exams", "icon": "exams",
     "keywords": "term results report cards publish papers grades"},
    {"slug": "exam-marks", "label": "Exam marks", "href": "/exams/marks", "roles": (Role.ADMIN, Role.PRINCIPAL, Role.TEACHER), "group": "Teaching & exams",
     "icon": "file", "mobile_for": (Role.TEACHER,), "short": "Exam marks", "keywords": "enter marks subject paper"},
    {"slug": "diary", "label": "Diary", "href": "/diary", "roles": Role.ALL, "group": "Teaching & exams", "icon": "programs",
     "mobile_for": (Role.PARENT, Role.STUDENT), "keywords": "homework daily notes"},
    {"slug": "staff", "label": "Employees", "href": "/staff", "roles": (Role.ADMIN, Role.PRINCIPAL, Role.ACCOUNTS), "group": "HR & payroll", "icon": "employees",
     "keywords": "employees teachers sign-in roles password left"},
    {"slug": "staff-attendance", "label": "Staff attendance", "href": "/staff/attendance", "roles": (Role.ADMIN, Role.PRINCIPAL, Role.ACCOUNTS), "group": "HR & payroll", "icon": "attendance",
     "keywords": "staff absent late leave daily"},
    {"slug": "staff-register", "label": "Staff register", "href": "/staff/register", "roles": (Role.ADMIN, Role.PRINCIPAL, Role.ACCOUNTS), "group": "HR & payroll", "icon": "file",
     "hub": True, "keywords": "staff monthly attendance print"},
    {"slug": "payroll", "label": "Payroll", "href": "/payroll", "roles": (Role.ADMIN, Role.ACCOUNTS), "group": "HR & payroll", "icon": "payroll",
     "keywords": "salary pay sheet slips month"},
    {"slug": "salaries", "label": "Salaries", "href": "/payroll/salaries", "roles": (Role.ADMIN, Role.ACCOUNTS), "group": "HR & payroll", "icon": "fees",
     "hub": True, "keywords": "basic allowances tax eobi provident fund"},
    {"slug": "advances", "label": "Advances", "href": "/payroll/advances", "roles": (Role.ADMIN, Role.ACCOUNTS), "group": "HR & payroll", "icon": "fees",
     "hub": True, "keywords": "loan advance instalment"},
    {"slug": "my-pay", "label": "My pay slips", "href": "/my-pay", "roles": (Role.ADMIN, Role.PRINCIPAL, Role.ACCOUNTS, Role.TEACHER),
     "group": "HR & payroll", "icon": "payroll", "keywords": "my salary slip"},
    {"slug": "fees", "label": "Fees", "href": "/fees", "roles": (Role.ADMIN, Role.ACCOUNTS, Role.PRINCIPAL), "group": "Fees & accounts", "icon": "fees",
     "keywords": "fee setup kinds of fee structures amounts tuition discount scholarship sibling fine bank student account"},
    {"slug": "pay", "label": "Take a payment", "href": "/fees/pay", "roles": (Role.ADMIN, Role.ACCOUNTS), "group": "Fees & accounts", "icon": "fees",
     "mobile_for": (Role.ACCOUNTS,), "short": "Pay", "keywords": "receive cash bank receipt counter"},
    {"slug": "challans", "label": "Challans", "href": "/fees/challans", "roles": STAFF, "group": "Fees & accounts", "icon": "printer",
     "keywords": "voucher monthly fee print bank arrears"},
    {"slug": "received", "label": "Fees received", "href": "/fees/payments", "roles": STAFF, "group": "Fees & accounts", "icon": "file",
     "keywords": "cash book daily collection receipts"},
    {"slug": "defaulters", "label": "Fee defaulters", "href": "/fees/defaulters", "roles": STAFF, "group": "Fees & accounts", "icon": "clock",
     "keywords": "defaulters late unpaid arrears"},

    {"slug": "approvals", "label": "Approvals", "href": "/fees/approvals", "roles": (Role.ADMIN,), "group": "Fees & accounts", "icon": "check-circle",
     "keywords": "approve let off waiver fine refund waiting"},
    {"slug": "admission-settings", "label": "Admission settings", "href": "/admissions/settings", "roles": (Role.ADMIN,), "group": "System",
     "icon": "settings", "keywords": "test totals examiners seats"},
    {"slug": "setup", "label": "School setup", "href": "/admin/setup", "roles": (Role.ADMIN,), "group": "System", "icon": "programs",
     "keywords": "sessions classes subjects sections logo colour color theme brand"},
    {"slug": "office-principal", "label": "Principal's office", "href": "/office/principal", "roles": (Role.ADMIN,), "group": "Other offices",
     "icon": "dashboard", "keywords": "portal switch panel principal"},
    {"slug": "office-accounts", "label": "Accounts office", "href": "/office/accounts", "roles": (Role.ADMIN,), "group": "Other offices",
     "icon": "fees", "keywords": "portal switch panel accounts fees cashier"},
    {"slug": "view-as", "label": "View as a person", "href": "/admin/view-as", "roles": (Role.ADMIN,), "group": "Other offices", "icon": "user",
     "keywords": "impersonate see their screens teacher parent student help"},
    {"slug": "choices", "label": "Dropdown lists", "href": "/admin/lists", "roles": (Role.ADMIN, Role.PRINCIPAL), "group": "System", "icon": "tasks",
     "keywords": "drop down options choices religion designation qualification heard reasons holidays exam names"},
    {"slug": "access", "label": "Access control", "href": "/admin/access", "roles": (Role.ADMIN,), "group": "System", "icon": "shield",
     "keywords": "roles permissions rights who can do what custom role fee clerk receptionist grant take away"},
    {"slug": "audit", "label": "Audit log", "href": "/admin/audit", "roles": (Role.ADMIN,), "group": "System", "icon": "shield",
     "keywords": "history who changed sign-ins"},
    {"slug": "two-step", "label": "Two-step sign-in", "href": "/account/two-step", "roles": (Role.ADMIN,), "group": "System", "icon": "key",
     "keywords": "authenticator code"},
]


def menu_for(roles: list[str], areas: dict | None = None) -> list[dict]:
    """The items this person sees, in order, each marked for the phone's bottom bar or not. `areas`: what Access control
    gave them (its pages show too)."""
    from app.access.areas import area_of

    mine = set(roles)
    held = set(areas or {})
    out = []
    for it in ITEMS:
        if not mine & set(it["roles"]) and area_of(it["href"]) not in held:
            continue
        mobile = it.get("mobile", False) and bool(mine & set(it["roles"])) or bool(mine & set(it.get("mobile_for", ())))
        out.append({**it, "mobile": mobile})
    return out


ORDER = ("", "Students", "Teaching & exams", "Communication", "Fees & accounts", "HR & payroll", "Store & assets", "Reports",
         "Other offices", "System")


def groups(items: list[dict]) -> list[tuple[str, list[dict]]]:
    """The menu as sections in vist_lms's order (app/nav.py nav_sections there): items without a group first, then
    each group with its items together."""
    by: dict[str, list[dict]] = {}
    for it in items:
        by.setdefault(it["group"], []).append(it)
    order = [g for g in ORDER if g in by] + [g for g in by if g not in ORDER]
    return [(g, by[g]) for g in order]


def portal_label(roles: list[str]) -> str:
    """The word under the school's name in the menu: the person's main role."""
    for r in (Role.ADMIN, Role.PRINCIPAL, Role.ACCOUNTS, Role.TEACHER, Role.PARENT, Role.STUDENT):
        if r in roles:
            return Role.LABELS.get(r, r)
    return ""
