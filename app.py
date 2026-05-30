"""
app.py — Metro Events Unified Flask App
========================================
Combines:
  1. Landing Page        →  GET /
  2. Client Portal       →  /auth, /dashboard (session-based)
  3. Admin REST API      →  /api/** (JWT-based)

Public routes:
  GET  /                 Landing page
  POST /contact          Contact form submission
  GET  /auth             Client login/register page
  POST /auth/login
  POST /auth/register
  GET  /logout

Client portal (session auth):
  GET  /dashboard
  POST /dashboard/inquire
  POST /dashboard/change
  POST /dashboard/review
  POST /dashboard/profile
  POST /dashboard/approve

Admin API (JWT auth):
  POST /api/auth/login
  POST /api/auth/logout
  GET  /api/auth/me
  GET/POST        /api/events
  GET/PUT/DELETE  /api/events/<id>
  POST            /api/events/<id>/advance-stage
  GET/POST        /api/staff
  GET/PUT/DELETE  /api/staff/<id>
  GET/POST        /api/checklist/<event_id>
  PUT/DELETE      /api/checklist/<event_id>/items/<item_id>
  GET/POST        /api/inventory
  GET/PUT/DELETE  /api/inventory/<id>
  GET/POST        /api/suppliers
  GET/PUT/DELETE  /api/suppliers/<id>
  GET/POST        /api/quotations
  GET/PUT/DELETE  /api/quotations/<id>
  GET/POST/DELETE /api/audit
  GET/PUT         /api/settings/access-codes
  GET/PUT         /api/settings
  GET             /api/dashboard
  GET             /api/health
  GET             /api/contacts        (admin view of contact leads)
  GET             /api/inquiries       (admin view of client inquiries)
  GET             /api/change-requests (admin view)
  GET             /api/reviews         (admin view)
"""

import json
import os
import re
from datetime import datetime, timedelta, timezone
from functools import wraps

from flask import (
    Flask, jsonify, request, g,
    render_template, redirect, url_for, session, flash,
)
from flask_jwt_extended import (
    JWTManager,
    create_access_token,
    get_jwt,
    get_jwt_identity,
    jwt_required,
    verify_jwt_in_request,
)
from werkzeug.security import check_password_hash, generate_password_hash

from db import get_db, init_db

# ── App setup ─────────────────────────────────────────────────────────────────
app = Flask(__name__)
app.config["JWT_SECRET_KEY"]        = os.environ.get("JWT_SECRET", "metro-events-dev-secret-change-me")
app.config["JWT_ACCESS_TOKEN_EXPIRES"] = timedelta(hours=8)
app.config["SECRET_KEY"]            = os.environ.get("SECRET_KEY", "metro-client-dev-key-change-me")
app.config["JSON_SORT_KEYS"]        = False

jwt = JWTManager(app)

# ── Role permissions ──────────────────────────────────────────────────────────
ACCESS = {
    "admin":       ["dashboard", "crm", "checklist", "crew", "warehouse", "supplier", "quotation", "audit"],
    "coordinator": ["dashboard", "crm", "checklist", "crew", "supplier", "quotation"],
    "designer":    ["dashboard", "checklist", "crew"],
    "warehouse":   ["dashboard", "warehouse"],
}

CRM_STAGES = ["New Inquiry", "Ocular Scheduled", "Proposal Sent", "Reserved", "Fully Booked", "Done"]

# ═══════════════════════════════════════════════════════════════════════════════
# DATABASE HELPERS
# ═══════════════════════════════════════════════════════════════════════════════

def get_conn():
    """Get a per-request DB connection (for client/session routes)."""
    if "db" not in g:
        g.db = get_db()
    return g.db


@app.teardown_appcontext
def close_db(error):
    db = g.pop("db", None)
    if db:
        db.close()


def row_to_dict(row):
    return dict(row) if row else None


def rows_to_list(rows):
    return [dict(r) for r in rows]


def query(sql, args=(), one=False):
    cur = get_conn().execute(sql, args)
    rows = cur.fetchall()
    return (rows[0] if rows else None) if one else rows


def mutate(sql, args=()):
    db = get_conn()
    cur = db.execute(sql, args)
    db.commit()
    return cur.lastrowid


def now_str():
    return datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")


def next_id(conn, table, prefix, id_col="id"):
    """Generate the next padded ID, e.g. EV-003."""
    rows = conn.execute(f"SELECT {id_col} FROM {table}").fetchall()
    nums = []
    for r in rows:
        m = re.search(r"\d+$", r[0] or "")
        if m:
            nums.append(int(m.group()))
    n = max(nums, default=0) + 1
    return f"{prefix}-{str(n).zfill(3)}"


# ═══════════════════════════════════════════════════════════════════════════════
# ADMIN API HELPERS
# ═══════════════════════════════════════════════════════════════════════════════

def require_module(module):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            verify_jwt_in_request()
            claims = get_jwt()
            role = claims.get("role", "")
            if module not in ACCESS.get(role, []):
                return jsonify(error=f"Access denied: your role ({role}) cannot access '{module}'."), 403
            return fn(*args, **kwargs)
        return wrapper
    return decorator


def require_role(*roles):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            verify_jwt_in_request()
            claims = get_jwt()
            role = claims.get("role", "")
            if role not in roles:
                return jsonify(error=f"Requires role: {', '.join(roles)}."), 403
            return fn(*args, **kwargs)
        return wrapper
    return decorator


def add_audit(conn, action, target=None, severity="info"):
    try:
        verify_jwt_in_request(optional=True)
        claims = get_jwt()
        staff = claims.get("name", "System")
        role  = claims.get("role", "system")
    except Exception:
        staff, role = "System", "system"
    conn.execute(
        "INSERT INTO audit_logs (staff,role,action,target,severity) VALUES (?,?,?,?,?)",
        (staff, role, action, target, severity),
    )


# ── Client auth decorator ─────────────────────────────────────────────────────
def login_required(f):
    @wraps(f)
    def wrapped(*args, **kwargs):
        if "client_id" not in session:
            return redirect(url_for("auth"))
        return f(*args, **kwargs)
    return wrapped


# ═══════════════════════════════════════════════════════════════════════════════
# LANDING PAGE
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/")
def landing():
    contact_ok = session.pop("contact_ok", False)
    return render_template("landing.html", contact_ok=contact_ok)


@app.route("/contact", methods=["POST"])
def contact():
    name  = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip()
    if name and email:
        mutate(
            "INSERT INTO contacts (name, email, event_type, event_date, message) VALUES (?,?,?,?,?)",
            (name, email,
             request.form.get("event_type", ""),
             request.form.get("event_date", ""),
             request.form.get("message", ""))
        )
        session["contact_ok"] = True
    return redirect(url_for("landing") + "#contact")


# ═══════════════════════════════════════════════════════════════════════════════
# CLIENT AUTH (session-based)
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/auth")
def auth():
    if "client_id" in session:
        return redirect(url_for("dashboard"))
    return render_template(
        "auth.html",
        mode=request.args.get("mode", "login"),
        error=session.pop("auth_error", None),
    )


@app.route("/auth/login", methods=["POST"])
def auth_login():
    email    = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    user = query("SELECT * FROM clients WHERE email = ?", (email,), one=True)
    if user and check_password_hash(user["password_hash"], password):
        session["client_id"]    = user["id"]
        session["client_name"]  = user["name"]
        session["client_email"] = user["email"]
        return redirect(url_for("dashboard"))
    session["auth_error"] = "Invalid email or password."
    return redirect(url_for("auth", mode="login"))


@app.route("/auth/register", methods=["POST"])
def auth_register():
    name     = request.form.get("name", "").strip()
    email    = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    if not name or not email or not password:
        session["auth_error"] = "All fields are required."
        return redirect(url_for("auth", mode="register"))
    if query("SELECT id FROM clients WHERE email = ?", (email,), one=True):
        session["auth_error"] = "An account with that email already exists."
        return redirect(url_for("auth", mode="register"))

    uid = mutate(
        "INSERT INTO clients (name, email, password_hash) VALUES (?,?,?)",
        (name, email, generate_password_hash(password))
    )

    # Seed a demo event for first-time clients
    first = name.split()[0]
    eid = mutate(
        """INSERT INTO client_events
             (client_id, event_name, event_date, venue, event_type, status, stage, proposal_status)
           VALUES (?,?,?,?,?,?,?,?)""",
        (uid, f"{first}'s Grand Event", "2025-12-14",
         "Grand Hyatt Manila", "Wedding", "Planning", 2, "pending")
    )
    for d, t, s in [
        ("Nov 25, 2025", "Final menu tasting",    "Pending"),
        ("Dec 1, 2025",  "Floor plan review",      "Scheduled"),
        ("Dec 10, 2025", "Rehearsal walk-through", "Scheduled"),
        ("Dec 14, 2025", "Wedding Day",            "Event Day"),
    ]:
        mutate(
            "INSERT INTO milestones (event_id, milestone_date, title, status) VALUES (?,?,?,?)",
            (eid, d, t, s)
        )

    session["client_id"]    = uid
    session["client_name"]  = name
    session["client_email"] = email
    return redirect(url_for("dashboard"))


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("landing"))


# ═══════════════════════════════════════════════════════════════════════════════
# CLIENT DASHBOARD (session-based)
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/dashboard")
@login_required
def dashboard():
    uid  = session["client_id"]
    tab  = request.args.get("tab", "events")
    user = query("SELECT * FROM clients WHERE id = ?", (uid,), one=True)

    events    = query("SELECT * FROM client_events   WHERE client_id=? ORDER BY created_at DESC", (uid,))
    inquiries = query("SELECT * FROM inquiries        WHERE client_id=? ORDER BY created_at DESC", (uid,))
    changes   = query("SELECT * FROM change_requests  WHERE client_id=? ORDER BY created_at DESC", (uid,))
    reviews   = query("SELECT * FROM reviews           WHERE client_id=? ORDER BY created_at DESC", (uid,))

    milestones = []
    if events:
        milestones = query("SELECT * FROM milestones WHERE event_id=?", (events[0]["id"],))

    flash_msg = session.pop("dash_flash", None)
    pipeline  = ["Inquiry", "Proposal", "Planning", "Finalizing", "Event Day", "Done"]

    return render_template(
        "dashboard.html",
        tab=tab, user=user,
        events=events, inquiries=inquiries, changes=changes, reviews=reviews,
        milestones=milestones, pipeline=pipeline,
        flash_msg=flash_msg,
    )


@app.route("/dashboard/inquire", methods=["POST"])
@login_required
def dashboard_inquire():
    mutate(
        """INSERT INTO inquiries
             (client_id, event_type, event_date, venue, guest_count, budget, notes)
           VALUES (?,?,?,?,?,?,?)""",
        (session["client_id"],
         request.form.get("event_type", ""),
         request.form.get("event_date", ""),
         request.form.get("venue", ""),
         request.form.get("guests", ""),
         request.form.get("budget", ""),
         request.form.get("notes", ""))
    )
    session["dash_flash"] = "inquiry_sent"
    return redirect(url_for("dashboard", tab="inquire"))


@app.route("/dashboard/change", methods=["POST"])
@login_required
def dashboard_change():
    desc = request.form.get("description", "").strip()
    if desc:
        mutate(
            "INSERT INTO change_requests (client_id, change_type, urgency, description) VALUES (?,?,?,?)",
            (session["client_id"],
             request.form.get("change_type", "Package / Add-on"),
             request.form.get("urgency", "Normal"),
             desc)
        )
        session["dash_flash"] = "change_sent"
    return redirect(url_for("dashboard", tab="change"))


@app.route("/dashboard/review", methods=["POST"])
@login_required
def dashboard_review():
    stars = int(request.form.get("stars", 0))
    if 1 <= stars <= 5:
        mutate(
            "INSERT INTO reviews (client_id, stars, comment) VALUES (?,?,?)",
            (session["client_id"], stars, request.form.get("comment", ""))
        )
        session["dash_flash"] = "review_sent"
    return redirect(url_for("dashboard", tab="review"))


@app.route("/dashboard/profile", methods=["POST"])
@login_required
def dashboard_profile():
    name = request.form.get("name", "").strip()
    if name:
        mutate(
            "UPDATE clients SET name=?, phone=?, address=? WHERE id=?",
            (name,
             request.form.get("phone", ""),
             request.form.get("address", ""),
             session["client_id"])
        )
        session["client_name"] = name
        session["dash_flash"]  = "profile_saved"
    return redirect(url_for("dashboard", tab="profile"))


@app.route("/dashboard/approve", methods=["POST"])
@login_required
def dashboard_approve():
    action = request.form.get("action")
    eid    = request.form.get("event_id")
    if action in ("approved", "changed") and eid:
        mutate(
            "UPDATE client_events SET proposal_status=? WHERE id=? AND client_id=?",
            (action, eid, session["client_id"])
        )
    return redirect(url_for("dashboard", tab="events"))


# ═══════════════════════════════════════════════════════════════════════════════
# ADMIN API — AUTH
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/api/auth/login", methods=["POST"])
def api_login():
    data        = request.get_json(silent=True) or {}
    username    = (data.get("username") or "").strip()
    password    = data.get("password") or ""
    access_code = (data.get("access_code") or "").strip()

    if not username or not password or not access_code:
        return jsonify(error="username, password, and access_code are required."), 400

    db   = get_db()
    user = row_to_dict(db.execute("SELECT * FROM staff WHERE username=? AND active=1", (username,)).fetchone())
    if not user or not check_password_hash(user["password"], password):
        return jsonify(error="Invalid credentials."), 401

    if user["role"] == "admin":
        expected = (
            db.execute("SELECT value FROM app_settings WHERE key='admin_access_code'").fetchone()
            or {"value": "admin123"}
        )["value"]
    else:
        row      = db.execute("SELECT code FROM access_codes WHERE role=?", (user["role"],)).fetchone()
        expected = row["code"] if row else None

    if not expected or access_code != expected:
        return jsonify(error="Invalid access code."), 401

    token = create_access_token(
        identity=user["id"],
        additional_claims={"role": user["role"], "name": user["name"]},
    )

    with get_db() as wdb:
        add_audit(wdb, "Logged in", "auth", "info")
        wdb.commit()

    user.pop("password", None)
    return jsonify(token=token, user=user)


@app.route("/api/auth/me", methods=["GET"])
@jwt_required()
def api_me():
    uid  = get_jwt_identity()
    user = row_to_dict(get_db().execute("SELECT * FROM staff WHERE id=?", (uid,)).fetchone())
    if not user:
        return jsonify(error="User not found."), 404
    user.pop("password", None)
    return jsonify(user)


# ═══════════════════════════════════════════════════════════════════════════════
# ADMIN API — EVENTS / CRM
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/api/events", methods=["GET"])
@require_module("crm")
def api_list_events():
    stage  = request.args.get("stage")
    q      = "SELECT * FROM events"
    params = []
    if stage:
        q += " WHERE stage=?"
        params.append(stage)
    q += " ORDER BY created_at DESC"
    return jsonify(rows_to_list(get_db().execute(q, params).fetchall()))


@app.route("/api/events", methods=["POST"])
@require_module("crm")
def api_create_event():
    data    = request.get_json(silent=True) or {}
    missing = [f for f in ("client", "event_name") if not data.get(f)]
    if missing:
        return jsonify(error=f"Missing fields: {', '.join(missing)}"), 400

    with get_db() as db:
        new_id = next_id(db, "events", "EV")
        db.execute(
            """INSERT INTO events
               (id,client,event_name,date,venue,package,coordinator,value,balance,stage)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (
                new_id,
                data.get("client", ""),
                data.get("event_name", ""),
                data.get("date", ""),
                data.get("venue", ""),
                data.get("package", "Classic Prestige"),
                data.get("coordinator", ""),
                float(data.get("value", 0)),
                float(data.get("balance", 0)),
                data.get("stage", "New Inquiry"),
            ),
        )
        _seed_checklist(db, new_id)
        add_audit(db, f"Created event {new_id}: {data.get('client')}", new_id)
        db.commit()

    event = row_to_dict(get_db().execute("SELECT * FROM events WHERE id=?", (new_id,)).fetchone())
    return jsonify(event), 201


@app.route("/api/events/<eid>", methods=["GET"])
@jwt_required()
def api_get_event(eid):
    event = row_to_dict(get_db().execute("SELECT * FROM events WHERE id=?", (eid,)).fetchone())
    if not event:
        return jsonify(error="Event not found."), 404
    return jsonify(event)


@app.route("/api/events/<eid>", methods=["PUT"])
@require_module("crm")
def api_update_event(eid):
    data = request.get_json(silent=True) or {}
    with get_db() as db:
        ev = db.execute("SELECT * FROM events WHERE id=?", (eid,)).fetchone()
        if not ev:
            return jsonify(error="Event not found."), 404
        db.execute(
            """UPDATE events SET
               client=?,event_name=?,date=?,venue=?,package=?,
               coordinator=?,value=?,balance=?,stage=?,updated_at=datetime('now')
               WHERE id=?""",
            (
                data.get("client", ev["client"]),
                data.get("event_name", ev["event_name"]),
                data.get("date", ev["date"]),
                data.get("venue", ev["venue"]),
                data.get("package", ev["package"]),
                data.get("coordinator", ev["coordinator"]),
                float(data.get("value", ev["value"])),
                float(data.get("balance", ev["balance"])),
                data.get("stage", ev["stage"]),
                eid,
            ),
        )
        add_audit(db, f"Updated event {eid}", eid)
        db.commit()
    return jsonify(row_to_dict(get_db().execute("SELECT * FROM events WHERE id=?", (eid,)).fetchone()))


@app.route("/api/events/<eid>/advance-stage", methods=["POST"])
@require_module("crm")
def api_advance_stage(eid):
    with get_db() as db:
        ev = db.execute("SELECT * FROM events WHERE id=?", (eid,)).fetchone()
        if not ev:
            return jsonify(error="Event not found."), 404
        current = ev["stage"]
        idx = CRM_STAGES.index(current) if current in CRM_STAGES else -1
        if idx == -1 or idx >= len(CRM_STAGES) - 1:
            return jsonify(error="Event is already at the final stage."), 400
        next_stage = CRM_STAGES[idx + 1]
        db.execute("UPDATE events SET stage=?, updated_at=datetime('now') WHERE id=?", (next_stage, eid))
        add_audit(db, f"Advanced {eid} → {next_stage}", eid)
        db.commit()
    return jsonify(stage=next_stage)


@app.route("/api/events/<eid>", methods=["DELETE"])
@require_role("admin")
def api_delete_event(eid):
    with get_db() as db:
        db.execute("DELETE FROM events WHERE id=?", (eid,))
        add_audit(db, f"Deleted event {eid}", eid, "danger")
        db.commit()
    return jsonify(message=f"Event {eid} deleted.")


# ═══════════════════════════════════════════════════════════════════════════════
# ADMIN API — CHECKLIST
# ═══════════════════════════════════════════════════════════════════════════════

CHECKLIST_TEMPLATE = {
    "Pre-Production": [
        "Confirm event date and venue with client",
        "Send and collect signed contract",
        "Receive down payment",
        "Finalize event theme and color palette",
        "Assign lead coordinator",
    ],
    "Fabrication": [
        "Create backdrop design mock-up",
        "Order fabrication materials",
        "Build and paint backdrop panels",
        "Fabricate table centerpieces",
    ],
    "Supplier": [
        "Book catering supplier",
        "Confirm florals order",
        "Coordinate with sound and lights team",
        "Collect supplier invoices",
    ],
    "Load-in": [
        "Load all decor items to truck",
        "Arrive at venue 4 hours before event",
        "Set up backdrop and stage",
        "Arrange table centerpieces and linens",
        "Sound check and lighting test",
    ],
    "Load-out": [
        "Dismantle backdrop and stage elements",
        "Pack and inventory all rental items",
        "Return items to warehouse",
        "File post-event report",
    ],
}
CAT_PREFIX = {"Pre-Production": "PP", "Fabrication": "FA", "Supplier": "SU", "Load-in": "LI", "Load-out": "LO"}


def _seed_checklist(conn, event_id):
    for cat, labels in CHECKLIST_TEMPLATE.items():
        prefix = CAT_PREFIX.get(cat, "IT")
        for i, label in enumerate(labels, 1):
            full_id = f"{event_id}_{prefix}-{str(i).zfill(3)}"
            conn.execute(
                """INSERT OR IGNORE INTO checklist_items
                   (id,event_id,category,label,done,photo_url,assigned_to)
                   VALUES (?,?,?,?,0,null,null)""",
                (full_id, event_id, cat, label),
            )


@app.route("/api/checklist/<eid>", methods=["GET"])
@require_module("checklist")
def api_get_checklist(eid):
    items = rows_to_list(
        get_db().execute(
            "SELECT * FROM checklist_items WHERE event_id=? ORDER BY category,id", (eid,)
        ).fetchall()
    )
    grouped = {}
    for item in items:
        item["done"] = bool(item["done"])
        grouped.setdefault(item["category"], []).append(item)
    return jsonify(grouped)


@app.route("/api/checklist/<eid>", methods=["POST"])
@require_module("checklist")
def api_add_checklist_item(eid):
    data  = request.get_json(silent=True) or {}
    cat   = data.get("category", "Pre-Production")
    label = (data.get("label") or "").strip()
    if not label:
        return jsonify(error="label is required."), 400
    with get_db() as db:
        prefix  = CAT_PREFIX.get(cat, "IT")
        count   = db.execute(
            "SELECT COUNT(*) FROM checklist_items WHERE event_id=? AND category=?", (eid, cat)
        ).fetchone()[0]
        item_id = f"{eid}_{prefix}-{str(count + 1).zfill(3)}"
        db.execute(
            "INSERT INTO checklist_items (id,event_id,category,label,done,photo_url,assigned_to) VALUES (?,?,?,?,0,?,?)",
            (item_id, eid, cat, label, data.get("photo_url"), data.get("assigned_to")),
        )
        db.commit()
    item = row_to_dict(get_db().execute("SELECT * FROM checklist_items WHERE id=?", (item_id,)).fetchone())
    item["done"] = bool(item["done"])
    return jsonify(item), 201


@app.route("/api/checklist/<eid>/items/<item_id>", methods=["PUT"])
@require_module("checklist")
def api_update_checklist_item(eid, item_id):
    data = request.get_json(silent=True) or {}
    with get_db() as db:
        row = db.execute("SELECT * FROM checklist_items WHERE id=? AND event_id=?", (item_id, eid)).fetchone()
        if not row:
            return jsonify(error="Item not found."), 404
        done = data.get("done", bool(row["done"]))
        db.execute(
            "UPDATE checklist_items SET label=?,done=?,photo_url=?,assigned_to=? WHERE id=?",
            (data.get("label", row["label"]), 1 if done else 0,
             data.get("photo_url", row["photo_url"]),
             data.get("assigned_to", row["assigned_to"]), item_id),
        )
        if "done" in data:
            add_audit(db, f"{'Checked' if done else 'Unchecked'}: {row['label']}", eid)
        db.commit()
    item = row_to_dict(get_db().execute("SELECT * FROM checklist_items WHERE id=?", (item_id,)).fetchone())
    item["done"] = bool(item["done"])
    return jsonify(item)


@app.route("/api/checklist/<eid>/items/<item_id>", methods=["DELETE"])
@require_module("checklist")
def api_delete_checklist_item(eid, item_id):
    with get_db() as db:
        db.execute("DELETE FROM checklist_items WHERE id=? AND event_id=?", (item_id, eid))
        db.commit()
    return jsonify(message="Item deleted.")


# ═══════════════════════════════════════════════════════════════════════════════
# ADMIN API — STAFF
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/api/staff", methods=["GET"])
@require_module("crew")
def api_list_staff():
    role_filter = request.args.get("role")
    if role_filter and role_filter != "all":
        rows = get_db().execute("SELECT * FROM staff WHERE role=?", (role_filter,)).fetchall()
    else:
        rows = get_db().execute("SELECT * FROM staff").fetchall()
    staff = rows_to_list(rows)
    for s in staff:
        s.pop("password", None)
        s["active"] = bool(s["active"])
    return jsonify(staff)


@app.route("/api/staff", methods=["POST"])
@require_module("crew")
def api_create_staff():
    data    = request.get_json(silent=True) or {}
    missing = [f for f in ("username", "password", "name", "role") if not data.get(f)]
    if missing:
        return jsonify(error=f"Missing fields: {', '.join(missing)}"), 400
    role = data["role"]
    with get_db() as db:
        if role != "admin":
            code_row = db.execute("SELECT code FROM access_codes WHERE role=?", (role,)).fetchone()
            expected = code_row["code"] if code_row else None
            if not expected or data.get("role_code") != expected:
                return jsonify(error="Invalid access code for this role."), 401
        if db.execute("SELECT id FROM staff WHERE username=?", (data["username"],)).fetchone():
            return jsonify(error="Username already exists."), 409
        new_id = next_id(db, "staff", "S")
        db.execute(
            """INSERT INTO staff (id,username,password,name,role,email,phone,call_time,active,tasks_count)
               VALUES (?,?,?,?,?,?,?,?,1,0)""",
            (new_id, data["username"], generate_password_hash(data["password"]),
             data["name"], role, data.get("email", ""), data.get("phone", ""),
             data.get("call_time", "08:00")),
        )
        add_audit(db, f"Created staff profile: {data['name']} (@{data['username']})", new_id)
        db.commit()
    user = row_to_dict(get_db().execute("SELECT * FROM staff WHERE id=?", (new_id,)).fetchone())
    user.pop("password", None)
    user["active"] = bool(user["active"])
    return jsonify(user), 201


@app.route("/api/staff/<sid>", methods=["GET"])
@require_module("crew")
def api_get_staff(sid):
    user = row_to_dict(get_db().execute("SELECT * FROM staff WHERE id=?", (sid,)).fetchone())
    if not user:
        return jsonify(error="Staff not found."), 404
    user.pop("password", None)
    user["active"] = bool(user["active"])
    return jsonify(user)


@app.route("/api/staff/<sid>", methods=["PUT"])
@require_module("crew")
def api_update_staff(sid):
    data = request.get_json(silent=True) or {}
    with get_db() as db:
        s = db.execute("SELECT * FROM staff WHERE id=?", (sid,)).fetchone()
        if not s:
            return jsonify(error="Staff not found."), 404
        new_pw  = data.get("password")
        pw_hash = generate_password_hash(new_pw) if new_pw else s["password"]
        db.execute(
            """UPDATE staff SET
               username=?,password=?,name=?,email=?,phone=?,call_time=?,active=?,tasks_count=?
               WHERE id=?""",
            (data.get("username", s["username"]), pw_hash,
             data.get("name", s["name"]), data.get("email", s["email"]),
             data.get("phone", s["phone"]), data.get("call_time", s["call_time"]),
             1 if data.get("active", bool(s["active"])) else 0,
             int(data.get("tasks_count", s["tasks_count"])), sid),
        )
        add_audit(db, f"Updated staff profile: {s['name']}", sid)
        db.commit()
    user = row_to_dict(get_db().execute("SELECT * FROM staff WHERE id=?", (sid,)).fetchone())
    user.pop("password", None)
    user["active"] = bool(user["active"])
    return jsonify(user)


@app.route("/api/staff/<sid>", methods=["DELETE"])
@require_role("admin")
def api_delete_staff(sid):
    if sid == "admin":
        return jsonify(error="Cannot delete the admin account."), 403
    with get_db() as db:
        s = db.execute("SELECT * FROM staff WHERE id=?", (sid,)).fetchone()
        if not s:
            return jsonify(error="Staff not found."), 404
        db.execute("DELETE FROM staff WHERE id=?", (sid,))
        add_audit(db, f"Deleted staff: {s['name']} (@{s['username']})", sid, "danger")
        db.commit()
    return jsonify(message=f"Staff {sid} deleted.")


# ═══════════════════════════════════════════════════════════════════════════════
# ADMIN API — INVENTORY
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/api/inventory", methods=["GET"])
@require_module("warehouse")
def api_list_inventory():
    cat = request.args.get("category")
    if cat:
        rows = get_db().execute("SELECT * FROM inventory WHERE category=? ORDER BY name", (cat,)).fetchall()
    else:
        rows = get_db().execute("SELECT * FROM inventory ORDER BY name").fetchall()
    return jsonify(rows_to_list(rows))


@app.route("/api/inventory", methods=["POST"])
@require_module("warehouse")
def api_create_inventory():
    data = request.get_json(silent=True) or {}
    if not data.get("name"):
        return jsonify(error="name is required."), 400
    with get_db() as db:
        new_id = next_id(db, "inventory", "INV")
        db.execute(
            """INSERT INTO inventory
               (id,name,category,quantity,unit,condition_val,location,notes,photo_url,assigned_event)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (new_id, data["name"], data.get("category", ""), int(data.get("quantity", 0)),
             data.get("unit", "pcs"), data.get("condition_val", "Good"),
             data.get("location", ""), data.get("notes", ""),
             data.get("photo_url"), data.get("assigned_event")),
        )
        add_audit(db, f"Added inventory item: {data['name']}", new_id)
        db.commit()
    return jsonify(row_to_dict(get_db().execute("SELECT * FROM inventory WHERE id=?", (new_id,)).fetchone())), 201


@app.route("/api/inventory/<iid>", methods=["GET"])
@require_module("warehouse")
def api_get_inventory(iid):
    item = row_to_dict(get_db().execute("SELECT * FROM inventory WHERE id=?", (iid,)).fetchone())
    if not item:
        return jsonify(error="Item not found."), 404
    return jsonify(item)


@app.route("/api/inventory/<iid>", methods=["PUT"])
@require_module("warehouse")
def api_update_inventory(iid):
    data = request.get_json(silent=True) or {}
    with get_db() as db:
        row = db.execute("SELECT * FROM inventory WHERE id=?", (iid,)).fetchone()
        if not row:
            return jsonify(error="Item not found."), 404
        db.execute(
            """UPDATE inventory SET
               name=?,category=?,quantity=?,unit=?,condition_val=?,
               location=?,notes=?,photo_url=?,assigned_event=?,updated_at=datetime('now')
               WHERE id=?""",
            (data.get("name", row["name"]), data.get("category", row["category"]),
             int(data.get("quantity", row["quantity"])), data.get("unit", row["unit"]),
             data.get("condition_val", row["condition_val"]), data.get("location", row["location"]),
             data.get("notes", row["notes"]), data.get("photo_url", row["photo_url"]),
             data.get("assigned_event", row["assigned_event"]), iid),
        )
        add_audit(db, f"Updated inventory: {row['name']}", iid)
        db.commit()
    return jsonify(row_to_dict(get_db().execute("SELECT * FROM inventory WHERE id=?", (iid,)).fetchone()))


@app.route("/api/inventory/<iid>", methods=["DELETE"])
@require_module("warehouse")
def api_delete_inventory(iid):
    with get_db() as db:
        row = db.execute("SELECT name FROM inventory WHERE id=?", (iid,)).fetchone()
        if not row:
            return jsonify(error="Item not found."), 404
        db.execute("DELETE FROM inventory WHERE id=?", (iid,))
        add_audit(db, f"Deleted inventory item: {row['name']}", iid, "warn")
        db.commit()
    return jsonify(message=f"Inventory item {iid} deleted.")


# ═══════════════════════════════════════════════════════════════════════════════
# ADMIN API — SUPPLIERS
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/api/suppliers", methods=["GET"])
@require_module("supplier")
def api_list_suppliers():
    return jsonify(rows_to_list(get_db().execute("SELECT * FROM suppliers ORDER BY name").fetchall()))


@app.route("/api/suppliers", methods=["POST"])
@require_module("supplier")
def api_create_supplier():
    data = request.get_json(silent=True) or {}
    if not data.get("name"):
        return jsonify(error="name is required."), 400
    with get_db() as db:
        new_id = next_id(db, "suppliers", "SUP")
        db.execute(
            """INSERT INTO suppliers
               (id,name,contact,phone,category,delivery_window,contract_status,dp_paid,outstanding,last_order)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (new_id, data["name"], data.get("contact", ""), data.get("phone", ""),
             data.get("category", ""), data.get("delivery_window", ""),
             data.get("contract_status", "Pending"),
             float(data.get("dp_paid", 0)), float(data.get("outstanding", 0)),
             data.get("last_order", "")),
        )
        add_audit(db, f"Added supplier: {data['name']}", new_id)
        db.commit()
    return jsonify(row_to_dict(get_db().execute("SELECT * FROM suppliers WHERE id=?", (new_id,)).fetchone())), 201


@app.route("/api/suppliers/<sid>", methods=["GET"])
@require_module("supplier")
def api_get_supplier(sid):
    sup = row_to_dict(get_db().execute("SELECT * FROM suppliers WHERE id=?", (sid,)).fetchone())
    if not sup:
        return jsonify(error="Supplier not found."), 404
    return jsonify(sup)


@app.route("/api/suppliers/<sid>", methods=["PUT"])
@require_module("supplier")
def api_update_supplier(sid):
    data = request.get_json(silent=True) or {}
    with get_db() as db:
        row = db.execute("SELECT * FROM suppliers WHERE id=?", (sid,)).fetchone()
        if not row:
            return jsonify(error="Supplier not found."), 404
        db.execute(
            """UPDATE suppliers SET
               name=?,contact=?,phone=?,category=?,delivery_window=?,
               contract_status=?,dp_paid=?,outstanding=?,last_order=?,updated_at=datetime('now')
               WHERE id=?""",
            (data.get("name", row["name"]), data.get("contact", row["contact"]),
             data.get("phone", row["phone"]), data.get("category", row["category"]),
             data.get("delivery_window", row["delivery_window"]),
             data.get("contract_status", row["contract_status"]),
             float(data.get("dp_paid", row["dp_paid"])),
             float(data.get("outstanding", row["outstanding"])),
             data.get("last_order", row["last_order"]), sid),
        )
        add_audit(db, f"Updated supplier: {row['name']}", sid)
        db.commit()
    return jsonify(row_to_dict(get_db().execute("SELECT * FROM suppliers WHERE id=?", (sid,)).fetchone()))


@app.route("/api/suppliers/<sid>", methods=["DELETE"])
@require_role("admin", "coordinator")
def api_delete_supplier(sid):
    with get_db() as db:
        row = db.execute("SELECT name FROM suppliers WHERE id=?", (sid,)).fetchone()
        if not row:
            return jsonify(error="Supplier not found."), 404
        db.execute("DELETE FROM suppliers WHERE id=?", (sid,))
        add_audit(db, f"Deleted supplier: {row['name']}", sid, "warn")
        db.commit()
    return jsonify(message=f"Supplier {sid} deleted.")


# ═══════════════════════════════════════════════════════════════════════════════
# ADMIN API — QUOTATIONS
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/api/quotations", methods=["GET"])
@require_module("quotation")
def api_list_quotations():
    rows = rows_to_list(get_db().execute("SELECT * FROM quotations ORDER BY created_at DESC").fetchall())
    for r in rows:
        r["addons"]    = json.loads(r.get("addons") or "[]")
        r["discounts"] = json.loads(r.get("discounts") or "[]")
    return jsonify(rows)


@app.route("/api/quotations", methods=["POST"])
@require_module("quotation")
def api_create_quotation():
    data = request.get_json(silent=True) or {}
    if not data.get("package_id"):
        return jsonify(error="package_id is required."), 400
    with get_db() as db:
        db.execute(
            "INSERT INTO quotations (event_id,package_id,addons,discounts,subtotal,total) VALUES (?,?,?,?,?,?)",
            (data.get("event_id"), data["package_id"],
             json.dumps(data.get("addons", [])), json.dumps(data.get("discounts", [])),
             float(data.get("subtotal", 0)), float(data.get("total", 0))),
        )
        qid = db.execute("SELECT last_insert_rowid()").fetchone()[0]
        add_audit(db, f"Created quotation #{qid}", str(qid))
        db.commit()
    q = row_to_dict(get_db().execute("SELECT * FROM quotations WHERE id=?", (qid,)).fetchone())
    q["addons"]    = json.loads(q.get("addons") or "[]")
    q["discounts"] = json.loads(q.get("discounts") or "[]")
    return jsonify(q), 201


@app.route("/api/quotations/<int:qid>", methods=["GET"])
@require_module("quotation")
def api_get_quotation(qid):
    q = row_to_dict(get_db().execute("SELECT * FROM quotations WHERE id=?", (qid,)).fetchone())
    if not q:
        return jsonify(error="Quotation not found."), 404
    q["addons"]    = json.loads(q.get("addons") or "[]")
    q["discounts"] = json.loads(q.get("discounts") or "[]")
    return jsonify(q)


@app.route("/api/quotations/<int:qid>", methods=["PUT"])
@require_module("quotation")
def api_update_quotation(qid):
    data = request.get_json(silent=True) or {}
    with get_db() as db:
        row = db.execute("SELECT * FROM quotations WHERE id=?", (qid,)).fetchone()
        if not row:
            return jsonify(error="Quotation not found."), 404
        db.execute(
            """UPDATE quotations SET
               event_id=?,package_id=?,addons=?,discounts=?,subtotal=?,total=?,updated_at=datetime('now')
               WHERE id=?""",
            (data.get("event_id", row["event_id"]), data.get("package_id", row["package_id"]),
             json.dumps(data.get("addons", json.loads(row["addons"] or "[]"))),
             json.dumps(data.get("discounts", json.loads(row["discounts"] or "[]"))),
             float(data.get("subtotal", row["subtotal"])), float(data.get("total", row["total"])), qid),
        )
        add_audit(db, f"Updated quotation #{qid}", str(qid))
        db.commit()
    q = row_to_dict(get_db().execute("SELECT * FROM quotations WHERE id=?", (qid,)).fetchone())
    q["addons"]    = json.loads(q.get("addons") or "[]")
    q["discounts"] = json.loads(q.get("discounts") or "[]")
    return jsonify(q)


@app.route("/api/quotations/<int:qid>", methods=["DELETE"])
@require_role("admin", "coordinator")
def api_delete_quotation(qid):
    with get_db() as db:
        if not db.execute("SELECT id FROM quotations WHERE id=?", (qid,)).fetchone():
            return jsonify(error="Quotation not found."), 404
        db.execute("DELETE FROM quotations WHERE id=?", (qid,))
        add_audit(db, f"Deleted quotation #{qid}", str(qid), "warn")
        db.commit()
    return jsonify(message=f"Quotation {qid} deleted.")


# ═══════════════════════════════════════════════════════════════════════════════
# ADMIN API — AUDIT LOGS
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/api/audit", methods=["GET"])
@require_module("audit")
def api_list_audit():
    limit    = int(request.args.get("limit", 200))
    severity = request.args.get("severity")
    if severity:
        rows = get_db().execute(
            "SELECT * FROM audit_logs WHERE severity=? ORDER BY timestamp DESC LIMIT ?",
            (severity, limit),
        ).fetchall()
    else:
        rows = get_db().execute(
            "SELECT * FROM audit_logs ORDER BY timestamp DESC LIMIT ?", (limit,)
        ).fetchall()
    return jsonify(rows_to_list(rows))


@app.route("/api/audit", methods=["POST"])
@require_module("audit")
def api_post_audit():
    data = request.get_json(silent=True) or {}
    with get_db() as db:
        add_audit(db, data.get("action", ""), data.get("target"), data.get("severity", "info"))
        db.commit()
    return jsonify(message="Logged."), 201


@app.route("/api/audit", methods=["DELETE"])
@require_role("admin")
def api_clear_audit():
    with get_db() as db:
        db.execute("DELETE FROM audit_logs")
        db.execute(
            "INSERT INTO audit_logs (staff,role,action,target,severity) VALUES (?,?,?,?,?)",
            ("System", "admin", "Cleared all audit logs", "audit_logs", "danger"),
        )
        db.commit()
    return jsonify(message="Audit log cleared.")


# ═══════════════════════════════════════════════════════════════════════════════
# ADMIN API — SETTINGS
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/api/settings/access-codes", methods=["GET"])
@require_module("audit")
def api_get_access_codes():
    rows  = get_db().execute("SELECT role,code FROM access_codes").fetchall()
    codes = {r["role"]: r["code"] for r in rows}
    admin_code = (
        get_db().execute("SELECT value FROM app_settings WHERE key='admin_access_code'").fetchone()
        or {"value": "admin123"}
    )["value"]
    codes["admin"] = admin_code
    return jsonify(codes)


@app.route("/api/settings/access-codes", methods=["PUT"])
@require_role("admin")
def api_update_access_codes():
    data = request.get_json(silent=True) or {}
    with get_db() as db:
        for role, code in data.items():
            if role == "admin":
                db.execute(
                    "INSERT OR REPLACE INTO app_settings (key,value) VALUES ('admin_access_code',?)", (code,)
                )
            else:
                db.execute("INSERT OR REPLACE INTO access_codes (role,code) VALUES (?,?)", (role, code))
        add_audit(db, "Updated access codes", "access_codes", "warn")
        db.commit()
    return jsonify(message="Access codes updated.")


@app.route("/api/settings", methods=["GET"])
@require_role("admin")
def api_get_settings():
    rows = get_db().execute("SELECT key,value FROM app_settings").fetchall()
    return jsonify({r["key"]: r["value"] for r in rows})


@app.route("/api/settings", methods=["PUT"])
@require_role("admin")
def api_update_settings():
    data = request.get_json(silent=True) or {}
    with get_db() as db:
        for key, value in data.items():
            db.execute("INSERT OR REPLACE INTO app_settings (key,value) VALUES (?,?)", (key, str(value)))
        db.commit()
    return jsonify(message="Settings updated.")


# ═══════════════════════════════════════════════════════════════════════════════
# ADMIN API — DASHBOARD SUMMARY
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/api/dashboard", methods=["GET"])
@jwt_required()
def api_dashboard():
    db           = get_db()
    events       = rows_to_list(db.execute("SELECT * FROM events").fetchall())
    active       = [e for e in events if e["stage"] not in ("Done", "New Inquiry")]
    pipeline     = sum(e["value"] for e in events)
    outstanding  = sum(e["balance"] for e in events)
    stage_counts = {}
    for e in events:
        stage_counts[e["stage"]] = stage_counts.get(e["stage"], 0) + 1
    staff_count    = db.execute("SELECT COUNT(*) FROM staff WHERE active=1").fetchone()[0]
    inv_count      = db.execute("SELECT COUNT(*) FROM inventory").fetchone()[0]
    sup_count      = db.execute("SELECT COUNT(*) FROM suppliers").fetchone()[0]
    client_count   = db.execute("SELECT COUNT(*) FROM clients").fetchone()[0]
    inquiry_count  = db.execute("SELECT COUNT(*) FROM inquiries WHERE status='Pending'").fetchone()[0]
    contact_count  = db.execute("SELECT COUNT(*) FROM contacts").fetchone()[0]
    recent_logs    = rows_to_list(
        db.execute("SELECT * FROM audit_logs ORDER BY timestamp DESC LIMIT 10").fetchall()
    )
    return jsonify(
        total_events=len(events),
        active_events=len(active),
        pipeline=pipeline,
        outstanding=outstanding,
        stage_counts=stage_counts,
        staff_count=staff_count,
        inventory_count=inv_count,
        supplier_count=sup_count,
        client_count=client_count,
        pending_inquiries=inquiry_count,
        contact_leads=contact_count,
        recent_activity=recent_logs,
    )


# ═══════════════════════════════════════════════════════════════════════════════
# ADMIN API — CLIENT-SIDE DATA VIEWS
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/api/contacts", methods=["GET"])
@require_module("crm")
def api_list_contacts():
    rows = get_db().execute("SELECT * FROM contacts ORDER BY created_at DESC").fetchall()
    return jsonify(rows_to_list(rows))


@app.route("/api/inquiries", methods=["GET"])
@require_module("crm")
def api_list_inquiries():
    rows = get_db().execute(
        """SELECT i.*, c.name as client_name, c.email as client_email
           FROM inquiries i JOIN clients c ON i.client_id = c.id
           ORDER BY i.created_at DESC"""
    ).fetchall()
    return jsonify(rows_to_list(rows))


@app.route("/api/change-requests", methods=["GET"])
@require_module("crm")
def api_list_change_requests():
    rows = get_db().execute(
        """SELECT cr.*, c.name as client_name, c.email as client_email
           FROM change_requests cr JOIN clients c ON cr.client_id = c.id
           ORDER BY cr.created_at DESC"""
    ).fetchall()
    return jsonify(rows_to_list(rows))


@app.route("/api/reviews", methods=["GET"])
@require_module("crm")
def api_list_reviews():
    rows = get_db().execute(
        """SELECT r.*, c.name as client_name
           FROM reviews r JOIN clients c ON r.client_id = c.id
           ORDER BY r.created_at DESC"""
    ).fetchall()
    return jsonify(rows_to_list(rows))


# ═══════════════════════════════════════════════════════════════════════════════
# HEALTH CHECK
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/api/health", methods=["GET"])
def health():
    return jsonify(status="ok", version="3.0.0", app="Metro Events")


# ─── Startup ──────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    init_db()
    with get_db() as db:
        if not db.execute("SELECT 1 FROM staff LIMIT 1").fetchone():
            import seed
            seed.seed()
    app.run(debug=True, port=5000)
