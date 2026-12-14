import os
import time

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import OAuth2PasswordRequestForm

from ..auth import verify_password, create_token, hash_password
from ..database import get_db
from ..models import User
from ..schemas import ActivateIn, SignupIn

router = APIRouter()
TEACHER_CODE = os.getenv("TEACHER_CODE", "change-this-code")
ALLOWED_DOMAIN = os.getenv("ALLOWED_EMAIL_DOMAIN", "")
failed = {}  # email -> times of recent wrong USN guesses


def session(user):
    return {"access_token": create_token(user), "token_type": "bearer",
            "role": user.role, "name": user.name}


def locked_out(email):
    now = time.time()
    failed[email] = [t for t in failed.get(email, []) if now - t < 900]
    return len(failed[email]) >= 5


@router.post("/login")
def login(form: OAuth2PasswordRequestForm = Depends(), db=Depends(get_db)):
    user = db.query(User).filter(User.email == form.username.strip().lower()).first()
    if not user or not verify_password(form.password, user.password_hash):
        raise HTTPException(401, "Wrong email or password. First time? Use Set password.")
    return session(user)


@router.post("/activate")
def activate(body: ActivateIn, db=Depends(get_db)):
    email = body.email.strip().lower()
    usn = body.usn.strip().upper()
    if len(body.password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters.")
    if locked_out(email):
        raise HTTPException(429, "Too many wrong attempts. Try again in 15 minutes.")
    user = db.query(User).filter(User.email == email, User.role == "student").first()
    if not user or not user.usn or user.usn.strip().upper() != usn:
        failed.setdefault(email, []).append(time.time())
        raise HTTPException(400, "We could not match that email and USN. Check them against your college record.")
    user.password_hash = hash_password(body.password)
    db.commit()
    return session(user)


@router.post("/signup")
def signup(body: SignupIn, db=Depends(get_db)):
    email = body.email.strip().lower()
    if body.role not in {"student", "teacher"}:
        raise HTTPException(400, "Choose student or teacher.")
    if not body.name.strip() or "@" not in email:
        raise HTTPException(400, "Enter your name and a valid email.")
    if ALLOWED_DOMAIN and not email.endswith("@" + ALLOWED_DOMAIN):
        raise HTTPException(400, f"Use your college email (@{ALLOWED_DOMAIN}).")
    if len(body.password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters.")
    if body.role == "teacher" and body.teacher_code != TEACHER_CODE:
        raise HTTPException(403, "Wrong teacher code. Ask your institution for it.")
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(400, "This email already has an account. If you are on the college list, use Set password on the login page.")
    user = User(name=body.name.strip(), email=email, role=body.role,
                password_hash=hash_password(body.password),
                batch=(body.batch or "").strip() or None)
    db.add(user)
    db.commit()
    return session(user)