import os
import shutil
import uuid
import re

from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlparse, parse_qs

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    UploadFile,
    File,
    Form
)

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy import func

from ..database import get_db
from ..auth import require_teacher, current_user

from ..models import (
    SpringboardCourse,
    StudentCourse,
    DailyProgress,
    CourseVideo,
    VideoProgress,
    User
)


router = APIRouter()

VIDEO_FOLDER = Path("uploads/videos")
VIDEO_FOLDER.mkdir(parents=True, exist_ok=True)

ALLOWED_EXTENSIONS = {".mp4", ".webm", ".mov"}


# =========================
# REQUEST MODELS
# =========================

class CourseCreate(BaseModel):
    course_name: str
    course_code: str | None = None
    description: str | None = ""
    course_url: str | None = None
    provider: str = "College Learning Platform"
    total_videos: int = 0
    total_duration_minutes: int = 0


class EnrollStudent(BaseModel):
    student_id: int


class VideoProgressUpdate(BaseModel):
    watched_seconds: int = Field(ge=0)
    last_position_seconds: int = Field(ge=0)
    completed: bool = False


# =========================
# YOUTUBE URL VALIDATION
# =========================

def get_youtube_id(url):
    try:
        parsed = urlparse(url.strip())

        if parsed.scheme not in ("http", "https"):
            return None

        host = (parsed.hostname or "").lower()

        if host == "youtu.be":
            video_id = parsed.path.strip("/").split("/")[0]

        elif host in (
            "youtube.com",
            "www.youtube.com",
            "m.youtube.com"
        ):
            if parsed.path == "/watch":
                video_id = parse_qs(
                    parsed.query
                ).get("v", [None])[0]

            elif parsed.path.startswith(("/embed/", "/shorts/")):
                parts = parsed.path.strip("/").split("/")
                video_id = parts[1] if len(parts) > 1 else None

            else:
                return None

        else:
            return None

        if video_id and re.fullmatch(
            r"[A-Za-z0-9_-]{11}", video_id
        ):
            return video_id

        return None

    except Exception:
        return None


# =========================
# COURSE RESPONSE
# =========================

def course_dict(course):
    return {
        "id": course.id,
        "course_name": course.course_name,
        "course_code": course.course_code,
        "description": course.description,
        "course_url": course.course_url,
        "provider": course.provider,
        "total_videos": course.total_videos,
        "total_duration_minutes": course.total_duration_minutes,
        "is_active": course.is_active
    }


# =========================
# VIDEO RESPONSE
# =========================

def video_dict(video, progress=None):

    video_url = None
    youtube_embed_url = None

    if video.video_type == "upload" and video.video_filename:
        video_url = f"/uploads/videos/{video.video_filename}"

    elif video.video_type == "external" and video.external_url:
        youtube_id = get_youtube_id(video.external_url)

        if youtube_id:
            youtube_embed_url = (
                f"https://www.youtube.com/embed/{youtube_id}"
            )

    return {
        "id": video.id,
        "course_id": video.course_id,
        "title": video.title,
        "description": video.description,
        "video_type": video.video_type,
        "video_url": video_url,
        "external_url": video.external_url,
        "embed_url": youtube_embed_url,
        "video_duration_seconds": video.video_duration_seconds,
        "video_order": video.video_order,
        "watched_seconds": (
            progress.watched_seconds if progress else 0
        ),
        "last_position_seconds": (
            progress.last_position_seconds if progress else 0
        ),
        "completion_percentage": (
            progress.completion_percentage if progress else 0
        ),
        "is_completed": (
            progress.is_completed if progress else False
        )
    }


# =========================
# TEACHER CREATES COURSE
# =========================

@router.post("/learning/courses")
def create_course(
    body: CourseCreate,
    db: Session = Depends(get_db),
    teacher: User = Depends(require_teacher)
):

    if not body.course_name.strip():
        raise HTTPException(400, "Course name is required.")

    if body.course_code:
        existing = db.query(SpringboardCourse).filter(
            SpringboardCourse.course_code == body.course_code
        ).first()

        if existing:
            raise HTTPException(400, "Course code already exists.")

    course = SpringboardCourse(**body.model_dump())

    db.add(course)
    db.commit()
    db.refresh(course)

    return course_dict(course)


# =========================
# TEACHER VIEWS ALL COURSES
# =========================

@router.get("/learning/courses")
def list_courses(
    db: Session = Depends(get_db),
    teacher: User = Depends(require_teacher)
):

    courses = db.query(SpringboardCourse).order_by(
        SpringboardCourse.id.desc()
    ).all()

    return [course_dict(course) for course in courses]


# =========================
# TEACHER DELETES A COURSE
# =========================

@router.delete("/learning/courses/{course_id}")
def delete_course(
    course_id: int,
    db: Session = Depends(get_db),
    teacher: User = Depends(require_teacher)
):

    course = db.query(SpringboardCourse).filter(
        SpringboardCourse.id == course_id
    ).first()

    if not course:
        raise HTTPException(404, "Course not found.")

    enrollments = db.query(StudentCourse).filter(
        StudentCourse.course_id == course_id
    ).all()

    enrollment_ids = [e.id for e in enrollments]

    videos = db.query(CourseVideo).filter(
        CourseVideo.course_id == course_id
    ).all()

    filenames = [
        video.video_filename
        for video in videos
        if video.video_type == "upload" and video.video_filename
    ]

    try:
        if enrollment_ids:
            db.query(DailyProgress).filter(
                DailyProgress.student_course_id.in_(enrollment_ids)
            ).delete(synchronize_session=False)

            db.query(VideoProgress).filter(
                VideoProgress.student_course_id.in_(enrollment_ids)
            ).delete(synchronize_session=False)

        db.query(CourseVideo).filter(
            CourseVideo.course_id == course_id
        ).delete(synchronize_session=False)

        db.query(StudentCourse).filter(
            StudentCourse.course_id == course_id
        ).delete(synchronize_session=False)

        db.delete(course)
        db.commit()

    except Exception:
        db.rollback()
        raise HTTPException(
            500,
            "Could not delete the course. Please try again."
        )

    for filename in filenames:
        try:
            safe_filename = Path(filename).name
            file_path = VIDEO_FOLDER / safe_filename

            if file_path.is_file():
                file_path.unlink()

        except OSError:
            pass

    return {
        "message": "Course deleted successfully.",
        "course_id": course_id
    }


# =========================
# TEACHER ENROLS ONE STUDENT
# =========================

@router.post("/learning/courses/{course_id}/enroll")
def enroll_student(
    course_id: int,
    body: EnrollStudent,
    db: Session = Depends(get_db),
    teacher: User = Depends(require_teacher)
):

    course = db.query(SpringboardCourse).filter(
        SpringboardCourse.id == course_id
    ).first()

    if not course:
        raise HTTPException(404, "Course not found.")

    student = db.query(User).filter(
        User.id == body.student_id,
        User.role == "student"
    ).first()

    if not student:
        raise HTTPException(404, "Student not found.")

    existing = db.query(StudentCourse).filter(
        StudentCourse.student_id == student.id,
        StudentCourse.course_id == course.id
    ).first()

    if existing:
        raise HTTPException(400, "Student is already enrolled.")

    enrollment = StudentCourse(
        student_id=student.id,
        course_id=course.id,
        enrolled_at=datetime.utcnow(),
        progress_source="video_tracking"
    )

    db.add(enrollment)
    db.commit()
    db.refresh(enrollment)

    return {
        "message": "Student enrolled successfully.",
        "enrollment_id": enrollment.id,
        "student": student.name,
        "branch": student.batch,
        "course": course.course_name
    }


# =========================
# TEACHER ENROLS ENTIRE BRANCH
# =========================

@router.post("/learning/courses/{course_id}/enroll-branch")
def enroll_branch(
    course_id: int,
    branch: str,
    db: Session = Depends(get_db),
    teacher: User = Depends(require_teacher)
):

    branch_name = branch.strip()

    if not branch_name:
        raise HTTPException(400, "Branch name is required.")

    course = db.query(SpringboardCourse).filter(
        SpringboardCourse.id == course_id
    ).first()

    if not course:
        raise HTTPException(404, "Course not found.")

    students = db.query(User).filter(
        User.role == "student",
        func.upper(func.trim(User.batch)) == branch_name.upper()
    ).all()

    if not students:
        raise HTTPException(404, "No students found in this branch.")

    student_ids = [student.id for student in students]

    existing_ids = {
        row[0]
        for row in db.query(StudentCourse.student_id).filter(
            StudentCourse.course_id == course.id,
            StudentCourse.student_id.in_(student_ids)
        ).all()
    }

    new_enrollments = []

    for student in students:
        if student.id not in existing_ids:
            new_enrollments.append(
                StudentCourse(
                    student_id=student.id,
                    course_id=course.id,
                    enrolled_at=datetime.utcnow(),
                    progress_source="video_tracking"
                )
            )

    if new_enrollments:
        db.add_all(new_enrollments)
        db.commit()

    return {
        "message": "Branch enrolment completed.",
        "branch": branch_name,
        "course": course.course_name,
        "total_students": len(students),
        "newly_enrolled": len(new_enrollments),
        "already_enrolled": len(existing_ids)
    }


# =========================
# TEACHER ADDS VIDEO
# UPLOAD OR YOUTUBE LINK
# =========================

@router.post("/learning/courses/{course_id}/videos")
def upload_video(
    course_id: int,
    title: str = Form(...),
    description: str = Form(""),
    duration_seconds: int = Form(0),
    video_order: int = Form(1),
    video_type: str = Form("upload"),
    external_url: str = Form(""),
    file: UploadFile | None = File(None),
    db: Session = Depends(get_db),
    teacher: User = Depends(require_teacher)
):

    course = db.query(SpringboardCourse).filter(
        SpringboardCourse.id == course_id
    ).first()

    if not course:
        raise HTTPException(404, "Course not found.")

    if not title.strip():
        raise HTTPException(400, "Video title is required.")

    if duration_seconds <= 0:
        raise HTTPException(
            400,
            "Enter the video duration in seconds."
        )

    if video_order < 1:
        raise HTTPException(
            400,
            "Video order must be at least 1."
        )

    video_type = video_type.strip().lower()

    filename = ""
    saved_file = None

    if video_type == "upload":

        if file is None:
            raise HTTPException(400, "Please select a video file.")

        extension = Path(file.filename or "").suffix.lower()

        if extension not in ALLOWED_EXTENSIONS:
            file.file.close()
            raise HTTPException(
                400,
                "Only MP4, WEBM and MOV videos are allowed."
            )

        filename = f"{uuid.uuid4().hex}{extension}"
        destination = VIDEO_FOLDER / filename

        try:
            with destination.open("wb") as output:
                shutil.copyfileobj(file.file, output)

            saved_file = destination

        except Exception:
            if destination.exists():
                destination.unlink()

            raise HTTPException(500, "Video upload failed.")

        finally:
            file.file.close()

    elif video_type == "external":

        if not external_url.strip():
            raise HTTPException(
                400,
                "Please enter a YouTube video link."
            )

        youtube_id = get_youtube_id(external_url)

        if not youtube_id:
            raise HTTPException(
                400,
                "Invalid YouTube link. Please enter a valid YouTube video URL."
            )

        external_url = (
            f"https://www.youtube.com/watch?v={youtube_id}"
        )

    else:
        raise HTTPException(
            400,
            "Video type must be upload or external."
        )

    try:
        video = CourseVideo(
            course_id=course.id,
            title=title.strip(),
            description=description,
            video_type=video_type,
            video_filename=filename,
            external_url=(
                external_url if video_type == "external" else None
            ),
            video_duration_seconds=duration_seconds,
            video_order=video_order
        )

        db.add(video)
        db.flush()

        course.total_videos = db.query(
            CourseVideo
        ).filter(
            CourseVideo.course_id == course.id
        ).count()

        total_seconds = db.query(
            func.coalesce(
                func.sum(CourseVideo.video_duration_seconds),
                0
            )
        ).filter(
            CourseVideo.course_id == course.id
        ).scalar() or 0

        course.total_duration_minutes = int(total_seconds // 60)

        db.commit()
        db.refresh(video)

    except Exception:
        db.rollback()

        if saved_file and saved_file.exists():
            saved_file.unlink()

        raise HTTPException(
            500,
            "Could not save video details."
        )

    return {
        "message": (
            "Video uploaded successfully."
            if video_type == "upload"
            else "YouTube video link added successfully."
        ),
        "video": video_dict(video)
    }


# =========================
# STUDENT VIEWS ENROLLED COURSES
# =========================

@router.get("/learning/student-courses")
def student_courses(
    db: Session = Depends(get_db),
    user: User = Depends(current_user)
):

    if user.role != "student":
        raise HTTPException(
            403,
            "Only students can access this page."
        )

    enrollments = db.query(StudentCourse).filter(
        StudentCourse.student_id == user.id
    ).all()

    result = []

    for enrollment in enrollments:
        course = enrollment.course

        if not course or not course.is_active:
            continue

        result.append({
            **course_dict(course),
            "enrollment_id": enrollment.id
        })

    return result


# =========================
# STUDENT VIEWS COURSE VIDEOS
# =========================

@router.get("/learning/student-courses/{course_id}/videos")
def student_course_videos(
    course_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(current_user)
):

    if user.role != "student":
        raise HTTPException(
            403,
            "Only students can access videos."
        )

    enrollment = db.query(StudentCourse).filter(
        StudentCourse.student_id == user.id,
        StudentCourse.course_id == course_id
    ).first()

    if not enrollment:
        raise HTTPException(
            403,
            "You are not enrolled in this course."
        )

    videos = db.query(CourseVideo).filter(
        CourseVideo.course_id == course_id
    ).order_by(
        CourseVideo.video_order,
        CourseVideo.id
    ).all()

    result = []

    for video in videos:
        progress = db.query(VideoProgress).filter(
            VideoProgress.student_course_id == enrollment.id,
            VideoProgress.video_id == video.id
        ).first()

        result.append(video_dict(video, progress))

    return result


# =========================
# AUTOMATIC VIDEO PROGRESS
# =========================

@router.post("/learning/videos/{video_id}/progress")
def update_video_progress(
    video_id: int,
    body: VideoProgressUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(current_user)
):

    if user.role != "student":
        raise HTTPException(
            403,
            "Only students can update video progress."
        )

    video = db.query(CourseVideo).filter(
        CourseVideo.id == video_id
    ).first()

    if not video:
        raise HTTPException(404, "Video not found.")

    enrollment = db.query(StudentCourse).filter(
        StudentCourse.student_id == user.id,
        StudentCourse.course_id == video.course_id
    ).first()

    if not enrollment:
        raise HTTPException(
            403,
            "You are not enrolled in this course."
        )

    duration = video.video_duration_seconds

    if duration <= 0:
        raise HTTPException(
            400,
            "Video duration is not configured by the teacher."
        )

    watched = min(body.watched_seconds, duration)
    position = min(body.last_position_seconds, duration)

    progress = db.query(VideoProgress).filter(
        VideoProgress.student_course_id == enrollment.id,
        VideoProgress.video_id == video.id
    ).first()

    if not progress:
        progress = VideoProgress(
            student_course_id=enrollment.id,
            video_id=video.id
        )
        db.add(progress)

    # Keep the highest recorded watched time.
    progress.watched_seconds = max(
        progress.watched_seconds or 0,
        watched
    )

    progress.last_position_seconds = position

    # Complete only when the actual player sends completed=True.
    if body.completed:
        progress.is_completed = True
        progress.watched_seconds = duration
        progress.last_position_seconds = duration
        progress.completion_percentage = 100.0

    elif progress.is_completed:
        progress.completion_percentage = 100.0

    else:
        progress.is_completed = False
        progress.completion_percentage = min(
            99.0,
            round(
                (progress.watched_seconds / duration) * 100,
                2
            )
        )

    progress.last_watched_at = datetime.utcnow()

    db.flush()

    # =========================
    # OVERALL PROGRESS
    # Counts only completed videos
    # =========================

    total_videos = db.query(CourseVideo).filter(
        CourseVideo.course_id == video.course_id
    ).count()

    completed_videos = db.query(VideoProgress).filter(
        VideoProgress.student_course_id == enrollment.id,
        VideoProgress.is_completed == True
    ).count()

    overall = (
        round(completed_videos / total_videos * 100, 2)
        if total_videos else 0
    )

    enrollment.overall_progress = overall
    enrollment.progress_source = "video_tracking"

    # =========================
    # DAILY PROGRESS
    # Average of watched video percentages
    # Includes partially watched videos
    # =========================

    today = date.today()

    today_video_records = db.query(VideoProgress).filter(
        VideoProgress.student_course_id == enrollment.id,
        func.date(VideoProgress.last_watched_at) == today.isoformat(),
        VideoProgress.watched_seconds > 0
    ).all()

    # Average percentage across videos watched today.
    if today_video_records:
        daily_percentage = round(
            sum(
                item.completion_percentage or 0
                for item in today_video_records
            ) / len(today_video_records),
            2
        )
    else:
        daily_percentage = 0

    # Count only videos actually completed today.
    completed_today = sum(
        1 for item in today_video_records
        if item.is_completed
    )

    # Total watched time recorded for today's video records.
    watched_today = sum(
        item.watched_seconds or 0
        for item in today_video_records
    )

    # =========================
    # SAVE DAILY PROGRESS
    # =========================

    daily = db.query(DailyProgress).filter(
        DailyProgress.student_course_id == enrollment.id,
        DailyProgress.activity_date == today
    ).first()

    if not daily:
        daily = DailyProgress(
            student_course_id=enrollment.id,
            activity_date=today
        )
        db.add(daily)

    daily.videos_completed = completed_today
    daily.minutes_spent = int(watched_today // 60)
    daily.daily_progress = daily_percentage
    daily.overall_progress = overall
    daily.recorded_at = datetime.utcnow()
    daily.source = "video_tracking"

    db.commit()

    return {
        "message": "Video progress saved.",
        "video_id": video.id,
        "watched_seconds": progress.watched_seconds,
        "completion_percentage": progress.completion_percentage,
        "is_completed": progress.is_completed,
        "daily_progress": daily_percentage,
        "overall_progress": overall
    }


# =========================
# TEACHER VIEWS ALL STUDENT PROGRESS
# INCLUDES STUDENTS WITH ZERO PROGRESS
# =========================

@router.get("/learning/teacher-progress")
def teacher_progress(
    activity_date: date | None = None,
    branch: str | None = None,
    db: Session = Depends(get_db),
    teacher: User = Depends(require_teacher)
):

    query = db.query(User).filter(
        User.role == "student"
    )

    if branch and branch.strip():
        query = query.filter(
            func.upper(func.trim(User.batch))
            == branch.strip().upper()
        )

    students = query.order_by(
        User.batch,
        User.name
    ).all()

    result = []

    for student in students:

        enrollments = db.query(StudentCourse).filter(
            StudentCourse.student_id == student.id
        ).all()

        if not enrollments:
            result.append({
                "student": student.name,
                "email": student.email,
                "branch": student.batch,
                "course_id": None,
                "course": None,
                "platform": None,
                "total_videos": 0,
                "date": (
                    activity_date or date.today()
                ).isoformat(),
                "videos_completed": 0,
                "minutes_spent": 0,
                "daily_progress": 0,
                "overall_progress": 0,
                "submission_status": "Not enrolled"
            })
            continue

        for enrollment in enrollments:

            course = enrollment.course

            if not course:
                continue

            progress_query = db.query(DailyProgress).filter(
                DailyProgress.student_course_id == enrollment.id
            )

            if activity_date:
                progress_query = progress_query.filter(
                    DailyProgress.activity_date == activity_date
                )

            record = progress_query.order_by(
                DailyProgress.activity_date.desc(),
                DailyProgress.recorded_at.desc()
            ).first()

            videos_completed = (
                record.videos_completed or 0
                if record else 0
            )

            minutes_spent = (
                record.minutes_spent or 0
                if record else 0
            )

            daily_progress = (
                record.daily_progress or 0
                if record else 0
            )

            overall_progress = (
                record.overall_progress
                if record and record.overall_progress is not None
                else (enrollment.overall_progress or 0)
            )

            result.append({
                "student": student.name,
                "email": student.email,
                "branch": student.batch,
                "course_id": course.id,
                "course": course.course_name,
                "platform": (
                    course.provider or "College Learning Platform"
                ),
                "total_videos": course.total_videos or 0,
                "date": (
                    record.activity_date.isoformat()
                    if record else (
                        activity_date or date.today()
                    ).isoformat()
                ),
                "videos_completed": videos_completed,
                "minutes_spent": minutes_spent,
                "daily_progress": daily_progress,
                "overall_progress": overall_progress,
                "submission_status": (
                    "Completed"
                    if overall_progress >= 100
                    else "Automatically tracked"
                    if record
                    else "Not started"
                )
            })

    return result