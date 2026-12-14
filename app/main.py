import os

from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from .database import engine, ensure_columns, create_tables
from .routers import auth, students, activities, assignments, learning

os.makedirs("uploads", exist_ok=True)

# Create all database tables
create_tables()

# Update existing database columns
ensure_columns()

app = FastAPI(title="Student Activity Tracker")

# Register routers
for module in (auth, students, activities, assignments, learning):
    app.include_router(module.router)

app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")
app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/", include_in_schema=False)
def home():
    return RedirectResponse("/static/login.html")