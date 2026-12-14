import os
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from ..auth import current_user, require_teacher
from ..database import get_db
from ..models import Activity, Assignment, User
from ..schemas import RejectIn, StatusIn, assignment_dict

router = APIRouter()
STATUSES = {"not_started", "in_progress", "completed"}
CERT_TYPES = {".pdf", ".png", ".jpg", ".jpeg"}
MAX_BYTES = 5_000_000


@router.get("/dashboard/summary")
def summary(db=Depends(get_db), _=Depends(require_teacher)):
    items = [assignment_dict(a) for a in db.query(Assignment).all()]
    count = lambda s: sum(i["status"] == s for i in items)
    return {"students": db.query(User).filter(User.role == "student").count(),
            "total": len(items), "completed": count("completed"),
            "in_progress": count("in_progress"), "not_started": count("not_started"),
            "overdue": sum(i["overdue"] for i in items)}


@router.get("/assignments")
def list_assignments(status: str | None = None, activity_id: int | None = None,
                     student_id: int | None = None, batch: str | None = None,
                     overdue: bool = False, q: str | None = None,
                     db=Depends(get_db), _=Depends(require_teacher)):
    query = db.query(Assignment).join(User, Assignment.student_id == User.id)
    if status:
        query = query.filter(Assignment.status == status)
    if activity_id:
        query = query.filter(Assignment.activity_id == activity_id)
    if student_id:
        query = query.filter(Assignment.student_id == student_id)
    if batch:
        query = query.filter(User.batch == batch)
    if q:
        query = query.filter(User.name.ilike(f"%{q}%"))
    items = [assignment_dict(a) for a in query.order_by(User.name).all()]
    return [i for i in items if i["overdue"]] if overdue else items


@router.patch("/assignments/{aid}/verify")
def verify(aid: int, db=Depends(get_db), _=Depends(require_teacher)):
    a = db.get(Assignment, aid)
    if not a:
        raise HTTPException(404, "Assignment not found.")
    if not a.certificate_path:
        raise HTTPException(400, "No certificate uploaded yet.")
    a.verified = True
    a.reject_reason = None
    db.commit()
    return assignment_dict(a)


@router.patch("/assignments/{aid}/reject")
def reject(aid: int, body: RejectIn, db=Depends(get_db), _=Depends(require_teacher)):
    a = db.get(Assignment, aid)
    if not a:
        raise HTTPException(404, "Assignment not found.")
    if not a.certificate_path:
        raise HTTPException(400, "No certificate uploaded yet.")
    reason = body.reason.strip()
    if len(reason) < 3:
        raise HTTPException(400, "Give a reason so the student knows what to fix.")
    a.reject_reason = reason[:500]
    a.verified = False
    a.status = "in_progress"
    a.completed_at = None
    db.commit()
    return assignment_dict(a)


@router.get("/me/assignments")
def my_assignments(user=Depends(current_user)):
    return [assignment_dict(a) for a in user.assignments]


@router.get("/me/available")
def available(db=Depends(get_db), user=Depends(current_user)):
    taken = {a.activity_id for a in user.assignments}
    return [{"id": a.id, "title": a.title, "type": a.type, "description": a.description,
             "due_date": a.due_date.isoformat() if a.due_date else None}
            for a in db.query(Activity).order_by(Activity.id.desc()) if a.id not in taken]


@router.post("/me/enroll/{activity_id}")
def enroll(activity_id: int, db=Depends(get_db), user=Depends(current_user)):
    if user.role != "student":
        raise HTTPException(403, "Only students can choose activities.")
    if not db.get(Activity, activity_id):
        raise HTTPException(404, "Activity not found.")
    if any(a.activity_id == activity_id for a in user.assignments):
        raise HTTPException(400, "You already chose this activity.")
    a = Assignment(student_id=user.id, activity_id=activity_id)
    db.add(a)
    db.commit()
    return assignment_dict(a)


def own(db, user, aid):
    a = db.get(Assignment, aid)
    if not a or a.student_id != user.id:
        raise HTTPException(404, "Activity not found.")
    return a


@router.patch("/assignments/{aid}/status")
def set_status(aid: int, body: StatusIn, db=Depends(get_db), user=Depends(current_user)):
    if body.status not in STATUSES:
        raise HTTPException(400, "Unknown status.")
    a = own(db, user, aid)
    a.status = body.status
    if body.status == "in_progress" and not a.started_at:
        a.started_at = datetime.utcnow()
    a.completed_at = datetime.utcnow() if body.status == "completed" else None
    if body.status != "completed":
        a.verified = False
    db.commit()
    return assignment_dict(a)


@router.post("/assignments/{aid}/certificate")
def upload_certificate(aid: int, file: UploadFile = File(...),
                       db=Depends(get_db), user=Depends(current_user)):
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in CERT_TYPES:
        raise HTTPException(400, "Upload a PDF, PNG or JPG file.")
    a = own(db, user, aid)
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(400, "File is larger than 5 MB.")
    name = f"{uuid.uuid4().hex}{ext}"
    with open(os.path.join("uploads", name), "wb") as f:
        f.write(data)
    a.certificate_path = name
    a.verified = False
    a.reject_reason = None
    db.commit()
    return assignment_dict(a)