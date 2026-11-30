from fastapi import FastAPI, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import mysql.connector
import hashlib
import os
from typing import List
from datetime import date

# Initialize FastAPI application instance with metadata
app = FastAPI(title="SplitPulse Backend", version="1.0")

# ==========================================
# ENABLE CORS FOR FRONTEND COMMUNICATION
# ==========================================
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Allows all origins (including Live Server http://127.0.0.1:5500)
    allow_credentials=True,
    allow_methods=["*"],  # Allows all methods (GET, POST, etc.)
    allow_headers=["*"],  # Allows all headers
)

# ==========================================
# 1. SECURITY & PASSWORD HASHING SETUP
# ==========================================
def hash_password(password: str) -> str:
    """Securely hashes a password using sha256 with a salt."""
    salt = os.urandom(16).hex()
    pwd_hash = hashlib.sha256((password + salt).encode('utf-8')).hexdigest()
    return f"{salt}${pwd_hash}"

def verify_password(plain_password: str, stored_hash: str) -> bool:
    """Verifies a password against the stored hash."""
    try:
        salt, pwd_hash = stored_hash.split('$')
        return hashlib.sha256((plain_password + salt).encode('utf-8')).hexdigest() == pwd_hash
    except Exception:
        return False

# ==========================================
# 2. DATABASE CONNECTION HELPER
# ==========================================
def get_db_connection():
    """Establishes and returns a connection to the MySQL database."""
    return mysql.connector.connect(
        host="localhost",           # MySQL Host
        user="root",                # Your MySQL username
        password="Vivek@135791113",    # Your MySQL password
        database="splitpulse_db"    # Target database name
    )

# ==========================================
# 3. PYDANTIC MODELS (Data Validation)
# ==========================================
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
    expense_date: str  # Format: "YYYY-MM-DD"

# ==========================================
# 4. ROOT / WELCOME ENDPOINT
# ==========================================
@app.get("/")
def read_root():
    """Default welcome route so opening http://127.0.0.1:8000/ doesn't show 'Not Found'."""
    return {"message": "Welcome to SplitPulse Backend API!"}

# ==========================================
# 5. USER SIGN UP ENDPOINT
# ==========================================
@app.post("/api/signup")
def signup(user: UserSignup):
    db = get_db_connection()
    cursor = db.cursor()
    
    try:
        # Check if email exists
        cursor.execute("SELECT id FROM users WHERE email = %s", (user.email,))
        if cursor.fetchone():
            cursor.close()
            db.close()
            raise HTTPException(status_code=400, detail="Email already registered")

        # Hash password securely using hashlib
        hashed_password = hash_password(user.password)

        # Insert user
        cursor.execute(
            "INSERT INTO users (username, email, password_hash) VALUES (%s, %s, %s)",
            (user.username, user.email, hashed_password)
        )
        db.commit()
        user_id = cursor.lastrowid
        
        cursor.close()
        db.close()
        
        return {
            "message": "User registered successfully", 
            "user_id": user_id, 
            "username": user.username
        }
    except Exception as e:
        db.rollback()
        cursor.close()
        db.close()
        raise HTTPException(status_code=500, detail=str(e))

# ==========================================
# 6. USER SIGN IN ENDPOINT
# ==========================================
@app.post("/api/signin")
def signin(user: UserLogin):
    """Authenticates a user by matching email and verifying their password hash."""
    db = get_db_connection()
    cursor = db.cursor(dictionary=True)
    
    try:
        cursor.execute("SELECT * FROM users WHERE email = %s", (user.email,))
        db_user = cursor.fetchone()
        
        cursor.close()
        db.close()

        if not db_user or not verify_password(user.password, db_user['password_hash']):
            raise HTTPException(status_code=401, detail="Invalid email or password")

        return {
            "message": "Login successful", 
            "user": {
                "id": db_user['id'], 
                "username": db_user['username'], 
                "email": db_user['email']
            }
        }
    except Exception as e:
        cursor.close()
        db.close()
        raise HTTPException(status_code=500, detail=str(e))

# ==========================================
# 7. GROUPS ENDPOINTS
# ==========================================
@app.post("/api/groups")
def create_group(group: GroupCreate):
    """Creates a new group, saves it in MySQL, and adds its members with tokens."""
    db = get_db_connection()
    cursor = db.cursor()
    
    try:
        # Step 1: Insert the main group record into the `groups` table
        cursor.execute(
            "INSERT INTO `groups` (name, status, created_by) VALUES (%s, %s, %s)",
            (group.name, group.status, group.created_by)
        )
        db.commit()
        
        # Capture the auto-incremented ID of the newly created group
        group_id = cursor.lastrowid
        
        # Step 2: Loop through each member sent from the frontend and insert their tokens
        for m in group.members:
          cursor.execute(
    "INSERT INTO group_members (group_id, user_id, member_name, token_amount) VALUES (%s, %s, %s, %s)",
    (group_id, group.created_by, m.name, m.token)
)
        db.commit()
        
        cursor.close()
        db.close()
        
        return {
            "message": "Group created successfully in MySQL", 
            "group_id": group_id
        }
        
    except Exception as e:
        db.rollback() # Roll back changes if any database error occurs
        cursor.close()
        db.close()
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/groups/{user_id}")
def get_user_groups(user_id: int):
    """Fetches all groups created by or associated with a specific user with token balances."""
    db = get_db_connection()
    cursor = db.cursor(dictionary=True)
    
    try:
        cursor.execute("""
            SELECT g.*, COALESCE(SUM(gm.token_amount), 0) as rawBalance
            FROM `groups` g
            LEFT JOIN group_members gm ON g.id = gm.group_id
            WHERE g.created_by = %s
            GROUP BY g.id
        """, (user_id,))
        groups = cursor.fetchall()
        
        cursor.close()
        db.close()
        return {"groups": groups}
    except Exception as e:
        cursor.close()
        db.close()
        raise HTTPException(status_code=500, detail=str(e))

# ==========================================
# 8. EXPENSES ENDPOINTS
# ==========================================
@app.post("/api/expenses")
def add_expense(expense: ExpenseCreate):
    """Records a new shared expense bill into the MySQL database."""
    db = get_db_connection()
    cursor = db.cursor()
    
    try:
        cursor.execute(
            "INSERT INTO expenses (group_id, paid_by_user_id, description, amount, expense_date) VALUES (%s, %s, %s, %s, %s)",
            (expense.group_id, expense.paid_by_user_id, expense.description, expense.amount, expense.expense_date)
        )
        db.commit()
        expense_id = cursor.lastrowid
        
        cursor.close()
        db.close()
        return {"message": "Expense added successfully to MySQL", "expense_id": expense_id}
        
    except Exception as e:
        db.rollback()
        cursor.close()
        db.close()
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/expenses/{group_id}")
def get_group_expenses(group_id: int):
    """Fetches all expense records for a specific group from MySQL."""
    db = get_db_connection()
    cursor = db.cursor(dictionary=True)
    
    try:
        cursor.execute("SELECT * FROM expenses WHERE group_id = %s", (group_id,))
        expenses = cursor.fetchall()
        
        cursor.close()
        db.close()
        return {"expenses": expenses}
    except Exception as e:
        cursor.close()
        db.close()
        raise HTTPException(status_code=500, detail=str(e))

# ==========================================
# 9. DELETE GROUP ENDPOINT
# ==========================================
@app.delete("/api/groups/{group_id}")
def delete_group(group_id: int):
    """Deletes a group and all its associated members and expenses from MySQL."""
    db = get_db_connection()
    cursor = db.cursor()

    try:
        # Delete expenses first (foreign key constraint)
        cursor.execute("DELETE FROM expenses WHERE group_id = %s", (group_id,))

        # Delete group members
        cursor.execute("DELETE FROM group_members WHERE group_id = %s", (group_id,))

        # Delete the group itself
        cursor.execute("DELETE FROM `groups` WHERE id = %s", (group_id,))

        db.commit()

        cursor.close()
        db.close()

        return {"message": "Group deleted successfully from MySQL"}
    except Exception as e:
        db.rollback()
        cursor.close()
        db.close()
        raise HTTPException(status_code=500, detail=str(e))

# ==========================================
# 10. GROUP MEMBERS ENDPOINT
# ==========================================
@app.get("/api/group-members/{group_id}")
def get_group_members(group_id: int):
    """Fetches all members with their token amounts for a specific group from MySQL."""
    db = get_db_connection()
    cursor = db.cursor(dictionary=True)

    try:
        cursor.execute("SELECT member_name, token_amount FROM group_members WHERE group_id = %s", (group_id,))
        members = cursor.fetchall()

        cursor.close()
        db.close()
        return {"members": members}
    except Exception as e:
        cursor.close()
        db.close()
        raise HTTPException(status_code=500, detail=str(e))