import os
import psycopg
from psycopg.rows import dict_row
from dotenv import load_dotenv

load_dotenv()

database_url = os.getenv("DATABASE_URL")
if not database_url:
    raise RuntimeError("DATABASE_URL is not set. Add it to your .env file.")

with psycopg.connect(database_url, row_factory=dict_row) as db:
    with db.cursor() as cursor:
        cursor.execute('SELECT * FROM public."groups"')
        groups = cursor.fetchall()
        print("Groups:", groups)

        cursor.execute("SELECT * FROM public.group_members")
        members = cursor.fetchall()
        print("Members:", members)

        cursor.execute("SELECT * FROM public.expenses")
        expenses = cursor.fetchall()
        print("Expenses:", expenses)