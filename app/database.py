
import os

from sqlalchemy import (
    create_engine,
    text,
    inspect
)
from sqlalchemy.orm import sessionmaker, declarative_base


# =========================
# DATABASE CONNECTION
# =========================

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "sqlite:///./tracker.db"
)

# Convert Neon URL to psycopg SQLAlchemy format
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace(
        "postgres://",
        "postgresql+psycopg://",
        1
    )

elif DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace(
        "postgresql://",
        "postgresql+psycopg://",
        1
    )

connect_args = {}

if DATABASE_URL.startswith("sqlite"):
    connect_args = {
        "check_same_thread": False
    }

engine = create_engine(
    DATABASE_URL,
    connect_args=connect_args,
    pool_pre_ping=True
)

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False
)

Base = declarative_base()


# =========================
# DATABASE SESSION
# =========================

def get_db():
    db = SessionLocal()

    try:
        yield db
    finally:
        db.close()


# =========================
# ADD MISSING COLUMNS
# =========================

def ensure_columns():
    """Safely add missing columns to existing tables."""

    boolean_default = (
        "BOOLEAN DEFAULT TRUE"
        if engine.dialect.name == "postgresql"
        else "BOOLEAN DEFAULT 1"
    )

    wanted = {
        "assignments": {
            "reject_reason": "TEXT"
        },

        "users": {
            "usn": "TEXT"
        },

        "springboard_courses": {
            "total_videos": "INTEGER DEFAULT 0",
            "total_duration_minutes": "INTEGER DEFAULT 0",
            "is_active": boolean_default
        },

        "student_courses": {
            "progress_source": "TEXT DEFAULT 'student_reported'"
        },

        "course_videos": {
            "video_type": "TEXT DEFAULT 'upload'",
            "external_url": "TEXT"
        }
    }

    inspector = inspect(engine)

    with engine.begin() as conn:

        for table, columns in wanted.items():

            if not inspector.has_table(table):
                continue

            existing_columns = {
                column["name"]
                for column in inspector.get_columns(table)
            }

            for name, column_type in columns.items():

                if name not in existing_columns:

                    conn.execute(
                        text(
                            f'ALTER TABLE "{table}" '
                            f'ADD COLUMN "{name}" {column_type}'
                        )
                    )


# =========================
# CREATE DATABASE TABLES
# =========================

def create_tables():

    from . import models

    Base.metadata.create_all(
        bind=engine
    )
