from sqlalchemy import (
    Column,
    Integer,
    String,
    Text,
    Date,
    DateTime,
    Boolean,
    ForeignKey,
    UniqueConstraint,
    Float
)
from sqlalchemy.orm import relationship
from datetime import datetime

from .database import Base


# =========================
# USER MODEL
# =========================

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    email = Column(String, unique=True, nullable=False, index=True)
    password_hash = Column(String, nullable=False)
    role = Column(String, nullable=False)
    batch = Column(String)
    usn = Column(String)

    assignments = relationship(
        "Assignment",
        back_populates="student"
    )

    springboard_enrollments = relationship(
        "StudentCourse",
        back_populates="student"
    )


# =========================
# ACTIVITY MODEL
# =========================

class Activity(Base):
    __tablename__ = "activities"

    id = Column(Integer, primary_key=True)
    title = Column(String, nullable=False)
    type = Column(String, default="course")
    description = Column(Text, default="")
    due_date = Column(Date)
    created_by = Column(Integer, ForeignKey("users.id"))


# =========================
# ASSIGNMENT MODEL
# =========================

class Assignment(Base):
    __tablename__ = "assignments"

    __table_args__ = (
        UniqueConstraint("student_id", "activity_id"),
    )

    id = Column(Integer, primary_key=True)

    student_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=False
    )

    activity_id = Column(
        Integer,
        ForeignKey("activities.id"),
        nullable=False
    )

    status = Column(String, default="not_started")
    started_at = Column(DateTime)
    completed_at = Column(DateTime)
    certificate_path = Column(String)
    verified = Column(Boolean, default=False)
    reject_reason = Column(Text)

    student = relationship(
        "User",
        back_populates="assignments"
    )

    activity = relationship("Activity")


# =========================
# COURSE MODEL
# =========================

class SpringboardCourse(Base):
    __tablename__ = "springboard_courses"

    id = Column(Integer, primary_key=True)

    course_name = Column(String, nullable=False)
    course_code = Column(String, unique=True)
    description = Column(Text)
    course_url = Column(String)

    provider = Column(
        String,
        default="College Learning Platform"
    )

    total_videos = Column(Integer, default=0)
    total_duration_minutes = Column(Integer, default=0)

    is_active = Column(Boolean, default=True)

    enrollments = relationship(
        "StudentCourse",
        back_populates="course"
    )

    videos = relationship(
        "CourseVideo",
        back_populates="course"
    )


# =========================
# STUDENT COURSE MODEL
# =========================

class StudentCourse(Base):
    __tablename__ = "student_courses"

    __table_args__ = (
        UniqueConstraint("student_id", "course_id"),
    )

    id = Column(Integer, primary_key=True)

    student_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=False
    )

    course_id = Column(
        Integer,
        ForeignKey("springboard_courses.id"),
        nullable=False
    )

    enrolled_at = Column(DateTime)
    overall_progress = Column(Float, default=0.0)
    status = Column(String, default="not_started")
    certificate_path = Column(String)
    verified = Column(Boolean, default=False)

    progress_source = Column(
        String,
        default="student_reported"
    )

    student = relationship(
        "User",
        back_populates="springboard_enrollments"
    )

    course = relationship(
        "SpringboardCourse",
        back_populates="enrollments"
    )

    daily_records = relationship(
        "DailyProgress",
        back_populates="student_course"
    )

    video_progress = relationship(
        "VideoProgress",
        back_populates="student_course"
    )


# =========================
# DAILY PROGRESS MODEL
# =========================

class DailyProgress(Base):
    __tablename__ = "daily_progress"

    __table_args__ = (
        UniqueConstraint(
            "student_course_id",
            "activity_date"
        ),
    )

    id = Column(Integer, primary_key=True)

    student_course_id = Column(
        Integer,
        ForeignKey("student_courses.id"),
        nullable=False
    )

    activity_date = Column(Date, nullable=False)

    videos_completed = Column(Integer, default=0)
    minutes_spent = Column(Integer, default=0)

    daily_progress = Column(Float, default=0.0)
    overall_progress = Column(Float, default=0.0)

    recorded_at = Column(DateTime)

    source = Column(
        String,
        default="student_reported"
    )

    verified = Column(Boolean, default=False)

    student_course = relationship(
        "StudentCourse",
        back_populates="daily_records"
    )


# =========================
# COURSE VIDEO MODEL
# =========================

class CourseVideo(Base):
    __tablename__ = "course_videos"

    id = Column(Integer, primary_key=True)

    course_id = Column(
        Integer,
        ForeignKey("springboard_courses.id"),
        nullable=False
    )

    title = Column(String, nullable=False)
    description = Column(Text)

    # upload = uploaded video
    # external = external video link

    video_type = Column(
        String,
        default="upload"
    )

    video_filename = Column(
        String,
        nullable=False,
        default=""
    )

    external_url = Column(String, nullable=True)

    video_duration_seconds = Column(
        Integer,
        default=0
    )

    video_order = Column(Integer, default=1)

    uploaded_at = Column(
        DateTime,
        default=datetime.utcnow
    )

    course = relationship(
        "SpringboardCourse",
        back_populates="videos"
    )

    progress_records = relationship(
        "VideoProgress",
        back_populates="video"
    )


# =========================
# AUTOMATIC VIDEO PROGRESS MODEL
# =========================

class VideoProgress(Base):
    __tablename__ = "video_progress"

    __table_args__ = (
        UniqueConstraint(
            "student_course_id",
            "video_id"
        ),
    )

    id = Column(Integer, primary_key=True)

    student_course_id = Column(
        Integer,
        ForeignKey("student_courses.id"),
        nullable=False
    )

    video_id = Column(
        Integer,
        ForeignKey("course_videos.id"),
        nullable=False
    )

    watched_seconds = Column(
        Integer,
        default=0
    )

    last_position_seconds = Column(
        Integer,
        default=0
    )

    completion_percentage = Column(
        Float,
        default=0.0
    )

    is_completed = Column(
        Boolean,
        default=False
    )

    last_watched_at = Column(
        DateTime,
        default=datetime.utcnow
    )

    student_course = relationship(
        "StudentCourse",
        back_populates="video_progress"
    )

    video = relationship(
        "CourseVideo",
        back_populates="progress_records"
    )