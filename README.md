# Student activity tracker

Run these in Anaconda Prompt, from inside this folder:

    conda activate tracker
    pip install -r requirements.txt
    python seed.py
    uvicorn app.main:app --reload

Open http://127.0.0.1:8000  (API docs: http://127.0.0.1:8000/docs)

Demo logins created by seed.py:
- Teacher: teacher@school.com / teacher123
- Students: student1@school.com ... student10@school.com / student123

Before real use: set a SECRET_KEY environment variable and delete the demo accounts.
