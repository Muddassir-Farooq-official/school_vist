"""The dropdown lists and their ready-made entries. A school admin changes any of them on System → Dropdown lists;
"Other…" in every box still lets someone type something new."""
from __future__ import annotations

from app.students.models import REASONS

LISTS: dict[str, dict] = {
    "heard": {"label": "How they heard about the school", "where": "Admissions: a new inquiry",
              "values": ["Friends or family", "A brother or sister studies here", "Banner or board", "Facebook or Instagram", "WhatsApp",
                         "Newspaper", "The school's website", "Walked in", "A teacher of the school"]},
    "religion": {"label": "Religion", "where": "Students and admissions",
                 "values": ["Islam", "Christianity", "Hinduism", "Sikhism"]},
    "nationality": {"label": "Nationality", "where": "Students and admissions",
                    "values": ["Pakistani", "Afghan", "Overseas Pakistani"]},
    "previous_class": {"label": "Last class at the previous school", "where": "Students and admissions",
                       "values": ["Playgroup", "Nursery", "Prep", "Class 1", "Class 2", "Class 3", "Class 4", "Class 5", "Class 6", "Class 7",
                                  "Class 8", "Class 9", "Class 10", "Matric", "First Year", "Second Year", "O Level", "A Level"]},
    "student_leaving": {"label": "Why a student left", "where": "A student's Status & access",
                        "values": list(REASONS)},
    "admission_closed": {"label": "Why an applicant was not admitted", "where": "Admissions: closing an inquiry",
                         "values": ["Withdrew", "Did not come for the test", "Did not pass the test", "No seat left", "Fee too high",
                                    "Went to another school", "Could not be reached"]},
    "designation": {"label": "Job title (designation)", "where": "Employees",
                    "values": ["Teacher", "Senior Teacher", "Head Teacher", "Subject Specialist", "Lecturer", "Coordinator", "Vice Principal",
                               "Principal", "Accountant", "Clerk", "Receptionist", "Librarian", "Lab Assistant", "Computer Operator",
                               "Peon", "Guard", "Driver", "Cleaner", "Gardener", "Cook"]},
    "qualification": {"label": "Qualification", "where": "Employees",
                      "values": ["Matric", "Intermediate (FA / FSc)", "BA / BSc", "B.Ed.", "MA / MSc", "M.Ed.", "BS (4 years)", "MPhil", "PhD"]},
    "staff_leaving": {"label": "Why an employee left", "where": "An employee's Job, status & access",
                      "values": ["Resigned", "Retired", "Contract ended", "Moved to another city", "Better job elsewhere", "Dismissed", "Health"]},
    "holiday": {"label": "Holiday names", "where": "Attendance: holidays",
                "values": ["Summer vacation", "Winter vacation", "Eid ul Fitr", "Eid ul Adha", "Ashura", "12 Rabi ul Awal", "Kashmir Day",
                           "Pakistan Day", "Labour Day", "Independence Day", "Iqbal Day", "Quaid-e-Azam Day", "Spring break", "Exams"]},
    "exam_name": {"label": "Exam names", "where": "Exams: a new exam",
                  "values": ["First term", "Mid term", "Second term", "Final term", "Annual", "Send-up", "Monthly test", "Pre-board"]},
}
