"""
db.py — SQLite connection helper for Metro Events (unified app).
"""
import sqlite3
import os

DB_PATH = os.environ.get("DATABASE_URL", os.path.join(os.path.dirname(__file__), "metro_events.db"))


def get_db():
    """Return a sqlite3 connection with row_factory set to Row."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db():
    """Create all tables from schema.sql if they don't exist yet."""
    schema_path = os.path.join(os.path.dirname(__file__), "schema.sql")
    with get_db() as conn:
        with open(schema_path, "r") as f:
            conn.executescript(f.read())
    print(f"[db] Database initialised at {DB_PATH}")
