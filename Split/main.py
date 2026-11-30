from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List
import hashlib
import os
import psycopg
from psycopg.rows import dict_row
from dotenv import load_dotenv

load_dotenv()

app = FastAPI(title="SplitPulse Backend", version="1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DATABASE_URL = os.getenv("DATABASE_URL")


def get_db_connection():
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL is not set in environment variables.")
    return psycopg.connect(DATABASE_URL, row_factory=dict_row)


def hash_password(password: str) -> str:
    salt = os.urandom(16).hex()
    pwd_hash = hashlib.sha256((password + salt).encode("utf-8")).hexdigest()
    return f"{salt}${pwd_hash}"


def verify_password(plain_password: str, stored_hash: str) -> bool:
    try:
        salt, pwd_hash = stored_hash.split("$")
        return hashlib.sha256((plain_password + salt).encode("utf-8")).hexdigest() == pwd_hash
    except Exception:
        return False


class UserSignup(BaseModel):
    username: str
    email: str
    password: str


class UserLogin(BaseModel):
    email: str
    password: str


class MemberItem(BaseModel):
    name: str
    token: float = 0.0


class GroupCreate(BaseModel):
    name: str
    status: str = "Active"
    created_by: int
    members: List[MemberItem] = []


class ExpenseCreate(BaseModel):
    group_id: int
    paid_by_user_id: int
    description: str
    amount: float
    expense_date: str


@app.get("/")
def read_root():
    return {"message": "Welcome to SplitPulse Backend API!"}


@app.post("/api/signup")
def signup(user: UserSignup):
    try:
        with get_db_connection() as db:
            with db.cursor() as cursor:
                cursor.execute("SELECT id FROM public.users WHERE email = %s", (user.email,))
                if cursor.fetchone():
                    raise HTTPException(status_code=400, detail="Email already registered")

                hashed_password = hash_password(user.password)
                cursor.execute(
                    """
                    INSERT INTO public.users (username, email, password_hash)
                    VALUES (%s, %s, %s)
                    RETURNING id, username, email
                    """,
                    (user.username, user.email, hashed_password),
                )
                created = cursor.fetchone()
                db.commit()
                return {
                    "message": "User registered successfully",
                    "user_id": created["id"],
                    "username": created["username"],
                    "user": created,
                }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/signin")
def signin(user: UserLogin):
    try:
        with get_db_connection() as db:
            with db.cursor() as cursor:
                cursor.execute("SELECT * FROM public.users WHERE email = %s", (user.email,))
                db_user = cursor.fetchone()

        if not db_user or not verify_password(user.password, db_user["password_hash"]):
            raise HTTPException(status_code=401, detail="Invalid email or password")

        return {
            "message": "Login successful",
            "user": {
                "id": db_user["id"],
                "username": db_user["username"],
                "email": db_user["email"],
            },
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/groups")
def create_group(group: GroupCreate):
    try:
        with get_db_connection() as db:
            with db.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO public."groups" (name, status, created_by)
                    VALUES (%s, %s, %s)
                    RETURNING id
                    """,
                    (group.name, group.status, group.created_by),
                )
                group_id = cursor.fetchone()["id"]

                for m in group.members:
                    cursor.execute(
                        """
                        INSERT INTO public.group_members (group_id, user_id, member_name, token_amount)
                        VALUES (%s, %s, %s, %s)
                        """,
                        (group_id, group.created_by, m.name, m.token),
                    )
                db.commit()
                return {"message": "Group created successfully in Supabase", "group_id": group_id}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/groups/{user_id}")
def get_user_groups(user_id: int):
    try:
        with get_db_connection() as db:
            with db.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT g.*, COALESCE(SUM(gm.token_amount), 0) AS "rawBalance"
                    FROM public."groups" g
                    LEFT JOIN public.group_members gm ON g.id = gm.group_id
                    WHERE g.created_by = %s
                    GROUP BY g.id
                    """,
                    (user_id,),
                )
                groups = cursor.fetchall()
                return {"groups": groups}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/expenses")
def add_expense(expense: ExpenseCreate):
    try:
        with get_db_connection() as db:
            with db.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO public.expenses (group_id, paid_by_user_id, description, amount, expense_date)
                    VALUES (%s, %s, %s, %s, %s)
                    RETURNING id
                    """,
                    (
                        expense.group_id,
                        expense.paid_by_user_id,
                        expense.description,
                        expense.amount,
                        expense.expense_date,
                    ),
                )
                expense_id = cursor.fetchone()["id"]
                db.commit()
                return {"message": "Expense added successfully to Supabase", "expense_id": expense_id}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/expenses/{group_id}")
def get_group_expenses(group_id: int):
    try:
        with get_db_connection() as db:
            with db.cursor() as cursor:
                cursor.execute("SELECT * FROM public.expenses WHERE group_id = %s", (group_id,))
                expenses = cursor.fetchall()
                return {"expenses": expenses}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/api/groups/{group_id}")
def delete_group(group_id: int):
    try:
        with get_db_connection() as db:
            with db.cursor() as cursor:
                cursor.execute("DELETE FROM public.expenses WHERE group_id = %s", (group_id,))
                cursor.execute("DELETE FROM public.group_members WHERE group_id = %s", (group_id,))
                cursor.execute('DELETE FROM public."groups" WHERE id = %s', (group_id,))
                db.commit()
                return {"message": "Group deleted successfully from Supabase"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/group-members/{group_id}")
def get_group_members(group_id: int):
    try:
        with get_db_connection() as db:
            with db.cursor() as cursor:
                cursor.execute(
                    "SELECT member_name, token_amount FROM public.group_members WHERE group_id = %s",
                    (group_id,),
                )
                members = cursor.fetchall()
                return {"members": members}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))