"""Every table, imported in one place (migrations and the app's start-up use it)."""
from app.audit.models import AuditEvent  # noqa: F401
from app.auth.models import TwoFactor, User, UserRole  # noqa: F401
from app.backups.models import BackupRun, Heartbeat, ServerJob  # noqa: F401
from app.console.models import Licence  # noqa: F401
from app.students.models import AdmissionCounter, CertCounter, Certificate, Family, Student  # noqa: F401
from app.admissions.models import AdmissionClass, Applicant, AppCounter, Examiner, Seats  # noqa: F401
from app.school.models import ClassGroup, School, SchoolClass, Section, Session, Subject, SubjectCatalog  # noqa: F401
from app.fees.models import Challan, ChallanCounter, ChallanLine, FeeAmount, FeeHead, FeeSettings, Payment, ReceiptCounter, StudentFee  # noqa: F401
from app.fees.models import ChargeItem, Credit, Refund, StudentCharge  # noqa: F401
from app.attendance.models import Attendance, Correction, Holiday, MonthLock, RollCall  # noqa: F401
from app.messages.models import Notice, NoticeRead, PushDevice, PushKey  # noqa: F401
from app.exams.models import Exam, ExamMark, ExamSettings, Paper, Remark, Teaching  # noqa: F401
from app.timetable.models import DiaryEntry, Period, Slot, SubjectLoad, TeacherBusy, TimetableDraft, TimetableSettings  # noqa: F401
from app.staff.models import StaffDay, StaffProfile, StaffRegister  # noqa: F401
from app.payroll.models import Advance, Allowance, PayRun, PaySlip, SalaryTerms  # noqa: F401
from app.choices.models import ChoiceItem  # noqa: F401
from app.access.models import AccessChange, OfficeRole, OfficeRoleMember, PersonAccess  # noqa: F401
