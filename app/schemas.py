from datetime import date
from pydantic import BaseModel, Field


# =========================
# STUDENT SCHEMAS
# =========================

class StudentIn(BaseModel):
    name: str
    email: str
    password: str
    batch: str | None = None


class SignupIn(BaseModel):
    name: str
    email: str
    password: str
    role: str
    batch: str | None = None
    teacher_code: str | None = None


class ActivateIn(BaseModel):
    email: str
    usn: str
    password: str


# =========================
# ACTIVITY SCHEMAS
# =========================

class ActivityIn(BaseModel):
    title: str
    type: str = "course"
    description: str = ""
    due_date: date | None = None


class AssignIn(BaseModel):
    student_ids: list[int] = Field(default_factory=list)
    batch: str | None = None
    all_students: bool = False


class StatusIn(BaseModel):
    status: str


class RejectIn(BaseModel):
    reason: str


def assignment_dict(a):
    due = a.activity.due_date

    return {
        "id": a.id,
        "student_id": a.student_id,
        "student": a.student.name,
        "batch": a.student.batch,
        "activity_id": a.activity_id,
        "activity": a.activity.title,
        "type": a.activity.type,
        "status": a.status,
        "due_date": due.isoformat() if due else None,
        "overdue": bool(
            due and due < date.today()
            and a.status != "completed"
        ),
        "completed_at": (
            a.completed_at.isoformat()
            if a.completed_at else None
        ),
        "certificate_url": (
            f"/uploads/{a.certificate_path}"
            if a.certificate_path else None
        ),
        "verified": bool(a.verified),
        "rejected": bool(a.reject_reason),
        "reject_reason": a.reject_reason,
    }


# =========================
# LEARNING TRACKER SCHEMAS
# =========================

class CourseIn(BaseModel):
    course_name: str
    course_code: str | None = None
    description: str | None = None
    course_url: str | None = None
    provider: str = "Infosys Springboard"
    total_videos: int = Field(default=0, ge=0)
    total_duration_minutes: int = Field(default=0, ge=0)


class EnrollCourseIn(BaseModel):
    student_id: int


class DailyProgressIn(BaseModel):
    activity_date: date
    course_id: int
    videos_completed: int = Field(default=0, ge=0)
    minutes_spent: int = Field(default=0, ge=0)
    daily_progress: float = Field(default=0.0, ge=0, le=100)
    overall_progress: float = Field(default=0.0, ge=0, le=100)