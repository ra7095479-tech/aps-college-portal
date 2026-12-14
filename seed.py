"""Resets the database and fills it with demo data. Run: python seed.py"""
import random
from datetime import date, datetime, timedelta

from app.auth import hash_password
from app.database import Base, engine, SessionLocal
from app.models import User, Activity, Assignment

Base.metadata.drop_all(engine)
Base.metadata.create_all(engine)
db = SessionLocal()

teacher = User(name="Ms. Rao", email="teacher@school.com", role="teacher",
               password_hash=hash_password("teacher123"))
names = ["Aarav", "Diya", "Rohan", "Meera", "Karthik",
         "Ananya", "Vikram", "Sneha", "Arjun", "Priya"]
students = [User(name=n, email=f"student{i + 1}@school.com", role="student",
                 password_hash=hash_password("student123"),
                 batch="Batch A" if i < 5 else "Batch B")
            for i, n in enumerate(names)]
db.add_all([teacher, *students])
db.flush()

today = date.today()
activities = [
    Activity(title="Python basics course", type="course", due_date=today - timedelta(days=5), created_by=teacher.id),
    Activity(title="Data structures assignment", type="assignment", due_date=today + timedelta(days=7), created_by=teacher.id),
    Activity(title="Cybersecurity quiz", type="quiz", due_date=today + timedelta(days=3), created_by=teacher.id),
    Activity(title="Web development course", type="course", due_date=today + timedelta(days=21), created_by=teacher.id),
    Activity(title="Database design assignment", type="assignment", due_date=today - timedelta(days=1), created_by=teacher.id),
]
db.add_all(activities)
db.flush()

for s in students:
    for a in activities:
        status = random.choice(["not_started", "in_progress", "completed"])
        db.add(Assignment(
            student_id=s.id, activity_id=a.id, status=status,
            started_at=datetime.utcnow() if status != "not_started" else None,
            completed_at=datetime.utcnow() if status == "completed" else None))
db.commit()
print("Demo data ready. Teacher: teacher@school.com / teacher123")
