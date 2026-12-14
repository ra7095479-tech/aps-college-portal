import csv
import io
import os
import re
import secrets

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from ..auth import require_teacher, hash_password
from ..database import get_db
from ..models import (
    User,
    StudentCourse,
    DailyProgress,
    VideoProgress
)
from ..schemas import StudentIn, assignment_dict

router = APIRouter()

NAME_COLS = ("name", "student name", "full name")
EMAIL_COLS = ("email", "email id", "e-mail", "mail")
GROUP_COLS = ("branch", "batch", "class", "department")
USN_COLS = ("usn", "usn no", "usn number", "roll no", "roll number")


# =========================
# STUDENT STATISTICS
# =========================

def stats(u):
    total = len(u.assignments)
    done = sum(a.status == "completed" for a in u.assignments)

    return {
        "id": u.id,
        "name": u.name,
        "email": u.email,
        "batch": u.batch,
        "usn": u.usn,
        "total": total,
        "completed": done,
        "completion": round(done * 100 / total) if total else 0
    }


# =========================
# DISPLAY ALL STUDENTS
# WITH THEIR ACTIVITIES
# =========================

@router.get("/students")
def list_students(db=Depends(get_db), _=Depends(require_teacher)):

    students = db.query(User).filter(
        User.role == "student"
    ).order_by(User.batch, User.name).all()

    result = []

    for student in students:

        info = stats(student)

        info["assignments"] = [
            assignment_dict(a)
            for a in student.assignments
        ]

        result.append(info)

    return result


# =========================
# ADD STUDENT
# =========================

@router.post("/students")
def add_student(
    body: StudentIn,
    db=Depends(get_db),
    _=Depends(require_teacher)
):

    email = body.email.strip().lower()

    if db.query(User).filter(User.email == email).first():
        raise HTTPException(
            400,
            "A user with this email already exists."
        )

    if len(body.password) < 6:
        raise HTTPException(
            400,
            "Password must be at least 6 characters."
        )

    user = User(
        name=body.name.strip(),
        email=email,
        role="student",
        password_hash=hash_password(body.password),
        batch=(body.batch or "").strip() or None
    )

    db.add(user)
    db.commit()
    db.refresh(user)

    return stats(user)


# =========================
# DELETE ALL RELATED
# STUDENT DATA SAFELY
# =========================

def remove_student_data(db, user):

    # 1. Find all learning course enrolments
    enrollments = db.query(StudentCourse).filter(
        StudentCourse.student_id == user.id
    ).all()

    enrollment_ids = [e.id for e in enrollments]

    # 2. Delete daily learning progress
    if enrollment_ids:

        db.query(DailyProgress).filter(
            DailyProgress.student_course_id.in_(enrollment_ids)
        ).delete(synchronize_session=False)

        # 3. Delete video watching progress
        db.query(VideoProgress).filter(
            VideoProgress.student_course_id.in_(enrollment_ids)
        ).delete(synchronize_session=False)

    # 4. Delete learning course enrolments
    db.query(StudentCourse).filter(
        StudentCourse.student_id == user.id
    ).delete(synchronize_session=False)

    # 5. Delete assignments and uploaded certificates
    for assignment in list(user.assignments):

        if assignment.certificate_path:

            path = os.path.join(
                "uploads",
                assignment.certificate_path
            )

            if os.path.isfile(path):
                try:
                    os.remove(path)
                except OSError:
                    pass

        db.delete(assignment)

    # 6. Delete student account
    db.delete(user)


# =========================
# REMOVE ONE STUDENT
# =========================

@router.delete("/students/{student_id}")
def remove_student(
    student_id: int,
    db=Depends(get_db),
    _=Depends(require_teacher)
):

    user = db.get(User, student_id)

    if not user or user.role != "student":
        raise HTTPException(
            404,
            "Student not found."
        )

    try:
        remove_student_data(db, user)
        db.commit()

    except Exception:
        db.rollback()
        raise HTTPException(
            500,
            "Could not remove student and related records."
        )

    return {
        "message": "Student removed successfully.",
        "removed": 1
    }


# =========================
# REMOVE ALL STUDENTS
# =========================

@router.delete("/students")
def remove_all_students(
    confirm: str = "",
    db=Depends(get_db),
    _=Depends(require_teacher)
):

    if confirm != "DELETE":
        raise HTTPException(
            400,
            "Type DELETE to confirm removing all students."
        )

    students = db.query(User).filter(
        User.role == "student"
    ).all()

    removed_count = len(students)

    try:

        for user in students:
            remove_student_data(db, user)

        db.commit()

    except Exception:

        db.rollback()

        raise HTTPException(
            500,
            "Could not remove all students and related records."
        )

    return {
        "message": "All students removed successfully.",
        "removed": removed_count
    }


# =========================
# CLEAN BRANCH NAME
# =========================

def clean_group(value):

    s = re.sub(
        r"\s+",
        " ",
        value or ""
    ).strip().upper()

    s = re.sub(r"\[\s*", "[", s)

    return re.sub(r"\s*\]", "]", s)


# =========================
# FIND EXCEL/CVS COLUMN
# =========================

def find_col(header, options):

    return next(
        (header.index(h) for h in options if h in header),
        None
    )


# =========================
# READ CSV OR EXCEL FILE
# =========================

def read_rows(file: UploadFile):

    filename = (file.filename or "").lower()

    data = file.file.read(5_000_000)

    try:

        if filename.endswith(".xlsx"):

            try:
                from openpyxl import load_workbook

            except ImportError:

                raise HTTPException(
                    500,
                    "Excel support is not installed. Run: pip install openpyxl"
                )

            sheet = load_workbook(
                io.BytesIO(data),
                read_only=True,
                data_only=True
            ).active

            rows = [
                [
                    ("" if c is None else str(c)).strip()
                    for c in r
                ]
                for r in sheet.iter_rows(values_only=True)
            ]

        elif filename.endswith(".csv"):

            text = data.decode(
                "utf-8-sig",
                errors="replace"
            )

            rows = [
                [c.strip() for c in r]
                for r in csv.reader(io.StringIO(text))
            ]

        else:

            raise HTTPException(
                400,
                "Upload an .xlsx or .csv file."
            )

    except HTTPException:
        raise

    except Exception:

        raise HTTPException(
            400,
            "Could not read this file. Save it again as .xlsx or .csv."
        )

    start = next(
        (i for i, r in enumerate(rows) if any(r)),
        None
    )

    if start is None:
        raise HTTPException(
            400,
            "The file is empty."
        )

    header = [
        re.sub(r"\s+", " ", h).strip().lower()
        for h in rows[start]
    ]

    return header, rows[start + 1:], start + 2


# =========================
# IMPORT STUDENTS
# =========================

@router.post("/students/import")
def import_students(
    file: UploadFile = File(...),
    db=Depends(get_db),
    _=Depends(require_teacher)
):

    header, rows, first_line = read_rows(file)

    ui = find_col(header, USN_COLS)
    ni = find_col(header, NAME_COLS)
    ei = find_col(header, EMAIL_COLS)
    gi = find_col(header, GROUP_COLS)

    if ui is None or ni is None or ei is None:

        raise HTTPException(
            400,
            "The first row must have the headings: USN, name, email, branch."
        )

    existing = {
        u.email: u
        for u in db.query(User)
    }

    created = []
    updated = []
    skipped = []

    for line, row in enumerate(rows, start=first_line):

        if not any(row):
            continue

        row = row + [""] * (len(header) - len(row))

        name = row[ni]
        email = row[ei].lower()
        usn = row[ui].strip().upper()
        group = clean_group(row[gi]) if gi is not None else ""

        if not name or "@" not in email:

            skipped.append(
                f"Row {line}: needs a name and a valid email"
            )

        elif not usn:

            skipped.append(
                f"Row {line}: {email} has no USN"
            )

        elif email in existing:

            user = existing[email]

            if user.role == "student" and not user.usn:

                user.usn = usn
                updated.append(
                    f"{name} ({email})"
                )

            else:

                skipped.append(
                    f"Row {line}: {email} already exists"
                )

        else:

            user = User(
                name=name,
                email=email,
                role="student",
                usn=usn,
                batch=group or None,
                password_hash=hash_password(
                    secrets.token_urlsafe(24)
                )
            )

            db.add(user)

            existing[email] = user

            created.append({
                "name": name,
                "email": email,
                "usn": usn
            })

    db.commit()

    return {
        "created": created,
        "updated": updated,
        "skipped": skipped
    }


# =========================
# STUDENT DETAIL
# =========================

@router.get("/students/{student_id}")
def student_detail(
    student_id: int,
    db=Depends(get_db),
    _=Depends(require_teacher)
):

    user = db.get(User, student_id)

    if not user or user.role != "student":

        raise HTTPException(
            404,
            "Student not found."
        )

    info = stats(user)

    return {
        "student": info,
        "completion": info["completion"],
        "assignments": [
            assignment_dict(a)
            for a in user.assignments
        ]
    }