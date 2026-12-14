from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import or_

from ..auth import require_teacher
from ..database import get_db
from ..models import Activity, Assignment, User
from ..schemas import ActivityIn, AssignIn

router = APIRouter()


def activity_dict(a, db=None):
    result = {
        "id": a.id,
        "title": a.title,
        "type": a.type,
        "description": a.description,
        "due_date": a.due_date.isoformat() if a.due_date else None,
        "branches": []
    }

    if db is not None:
        branches = (
            db.query(User.batch)
            .join(Assignment, Assignment.student_id == User.id)
            .filter(Assignment.activity_id == a.id)
            .filter(User.batch.isnot(None))
            .distinct()
            .all()
        )

        result["branches"] = sorted({
            batch.strip()
            for (batch,) in branches
            if batch and batch.strip()
        })

    return result


# GET ALL ACTIVITIES
@router.get("/activities")
def list_activities(
    db=Depends(get_db),
    _=Depends(require_teacher)
):
    activities = (
        db.query(Activity)
        .order_by(Activity.id.desc())
        .all()
    )

    return [
        activity_dict(activity, db)
        for activity in activities
    ]


# CREATE ACTIVITY
@router.post("/activities")
def create_activity(
    body: ActivityIn,
    db=Depends(get_db),
    teacher=Depends(require_teacher)
):
    if body.type not in {
        "course",
        "certification",
        "assignment",
        "quiz",
        "workshop"
    }:
        raise HTTPException(400, "Choose a valid activity type.")

    if not body.title.strip():
        raise HTTPException(400, "Give the activity a title.")

    activity = Activity(
        **body.model_dump(),
        created_by=teacher.id
    )

    db.add(activity)
    db.commit()
    db.refresh(activity)

    return activity_dict(activity, db)


# ASSIGN ACTIVITY
@router.post("/activities/{activity_id}/assign")
def assign(
    activity_id: int,
    body: AssignIn,
    db=Depends(get_db),
    _=Depends(require_teacher)
):
    activity = db.get(Activity, activity_id)

    if not activity:
        raise HTTPException(404, "Activity not found.")

    query = db.query(User).filter(
        User.role == "student"
    )

    if not body.all_students:
        filters = []

        if body.student_ids:
            filters.append(
                User.id.in_(body.student_ids)
            )

        if body.batch:
            filters.append(
                User.batch == body.batch
            )

        if not filters:
            raise HTTPException(
                400,
                "Choose everyone, a branch or specific students."
            )

        query = query.filter(or_(*filters))

    already_assigned = {
        student_id
        for (student_id,) in (
            db.query(Assignment.student_id)
            .filter(Assignment.activity_id == activity_id)
            .all()
        )
    }

    new_assignments = [
        Assignment(
            student_id=student.id,
            activity_id=activity_id
        )
        for student in query.all()
        if student.id not in already_assigned
    ]

    db.add_all(new_assignments)
    db.commit()

    return {
        "message": "Activity assigned successfully.",
        "assigned": len(new_assignments)
    }


# DELETE ACTIVITY
@router.delete("/activities/{activity_id}")
def delete_activity(
    activity_id: int,
    db=Depends(get_db),
    _=Depends(require_teacher)
):
    activity = db.get(Activity, activity_id)

    if not activity:
        raise HTTPException(404, "Activity not found.")

    try:
        # Delete student assignments linked to this activity.
        db.query(Assignment).filter(
            Assignment.activity_id == activity_id
        ).delete(synchronize_session=False)

        # Delete the activity.
        db.delete(activity)

        db.commit()

        return {
            "message": "Activity and its student assignments deleted successfully.",
            "activity_id": activity_id
        }

    except Exception:
        db.rollback()

        raise HTTPException(
            500,
            "Could not delete activity. Please try again."
        )