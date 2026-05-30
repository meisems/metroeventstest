"""
seed.py — Populate Metro Events database with initial admin/staff data.
Run once:  python seed.py
"""
from werkzeug.security import generate_password_hash
from db import get_db, init_db

STAFF = [
    dict(id="S-001", username="mdelacruz", password="Coord@2025",
         name="Maria Dela Cruz", role="coordinator",
         email="maria@metroevents.ph", phone="09171234567", call_time="08:00", active=1, tasks_count=3),
    dict(id="S-002", username="jreyes", password="Design@2025",
         name="Jose Reyes", role="designer",
         email="jose@metroevents.ph", phone="09181234567", call_time="09:00", active=1, tasks_count=2),
    dict(id="S-003", username="asantos", password="Ware@2025",
         name="Ana Santos", role="warehouse",
         email="ana@metroevents.ph", phone="09191234567", call_time="07:00", active=1, tasks_count=1),
]

ACCESS_CODES = [
    ("coordinator", "coord123"),
    ("designer",    "design123"),
    ("warehouse",   "ware123"),
]

ADMIN_USER = dict(
    id="admin", username="admin", password="Admin@2025",
    name="Administrator", role="admin",
    email="admin@metroevents.ph", phone="",
    call_time="08:00", active=1, tasks_count=0,
)


def seed():
    init_db()
    with get_db() as conn:
        # Admin user
        if not conn.execute("SELECT id FROM staff WHERE id='admin'").fetchone():
            conn.execute(
                """INSERT INTO staff
                   (id,username,password,name,role,email,phone,call_time,active,tasks_count)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (ADMIN_USER["id"], ADMIN_USER["username"],
                 generate_password_hash(ADMIN_USER["password"]),
                 ADMIN_USER["name"], ADMIN_USER["role"], ADMIN_USER["email"],
                 ADMIN_USER["phone"], ADMIN_USER["call_time"],
                 ADMIN_USER["active"], ADMIN_USER["tasks_count"]),
            )
            print("[seed] Admin user created.")

        # Staff
        for s in STAFF:
            if not conn.execute("SELECT id FROM staff WHERE id=?", (s["id"],)).fetchone():
                conn.execute(
                    """INSERT INTO staff
                       (id,username,password,name,role,email,phone,call_time,active,tasks_count)
                       VALUES (?,?,?,?,?,?,?,?,?,?)""",
                    (s["id"], s["username"], generate_password_hash(s["password"]),
                     s["name"], s["role"], s["email"], s["phone"],
                     s["call_time"], s["active"], s["tasks_count"]),
                )
                print(f"[seed] Staff {s['name']} created.")

        # Access codes
        for role, code in ACCESS_CODES:
            conn.execute("INSERT OR IGNORE INTO access_codes (role,code) VALUES (?,?)", (role, code))

        # App settings
        conn.execute(
            "INSERT OR IGNORE INTO app_settings (key,value) VALUES ('admin_access_code','admin123')"
        )

        conn.commit()
    print("[seed] Done.")
    print()
    print("=" * 50)
    print("DEFAULT ADMIN CREDENTIALS")
    print("=" * 50)
    print(f"  Username    : admin")
    print(f"  Password    : Admin@2025")
    print(f"  Access Code : admin123")
    print("=" * 50)


if __name__ == "__main__":
    seed()
