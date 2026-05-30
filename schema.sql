-- Metro Events — Unified SQLite Schema
-- Combines Admin Dashboard + Client Portal + Landing Page

PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

-- ─── ADMIN STAFF / USERS (Admin Dashboard) ───────────────────────────────────
CREATE TABLE IF NOT EXISTS staff (
    id          TEXT PRIMARY KEY,           -- e.g. "admin", "S-001"
    username    TEXT NOT NULL UNIQUE,
    password    TEXT NOT NULL,              -- werkzeug hash
    name        TEXT NOT NULL,
    role        TEXT NOT NULL CHECK(role IN ('admin','coordinator','designer','warehouse')),
    email       TEXT DEFAULT '',
    phone       TEXT DEFAULT '',
    call_time   TEXT DEFAULT '08:00',
    active      INTEGER NOT NULL DEFAULT 1,
    tasks_count INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT DEFAULT (datetime('now'))
);

-- ─── CLIENT USERS (Client Portal) ───────────────────────────────────────────
CREATE TABLE IF NOT EXISTS clients (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT    NOT NULL,
    email         TEXT    UNIQUE NOT NULL,
    password_hash TEXT    NOT NULL,
    phone         TEXT    DEFAULT '',
    address       TEXT    DEFAULT '',
    created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ─── ADMIN EVENTS / CRM PIPELINE ────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS events (
    id          TEXT PRIMARY KEY,           -- e.g. "EV-001"
    client      TEXT NOT NULL,
    event_name  TEXT NOT NULL,
    date        TEXT,
    venue       TEXT,
    package     TEXT,
    coordinator TEXT,
    value       REAL NOT NULL DEFAULT 0,
    balance     REAL NOT NULL DEFAULT 0,
    stage       TEXT NOT NULL DEFAULT 'New Inquiry'
                    CHECK(stage IN ('New Inquiry','Ocular Scheduled','Proposal Sent',
                                    'Reserved','Fully Booked','Done')),
    created_at  TEXT DEFAULT (datetime('now')),
    updated_at  TEXT DEFAULT (datetime('now'))
);

-- ─── CLIENT EVENTS (Client Portal view) ─────────────────────────────────────
CREATE TABLE IF NOT EXISTS client_events (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    client_id       INTEGER NOT NULL,
    admin_event_id  TEXT REFERENCES events(id) ON DELETE SET NULL,
    event_name      TEXT NOT NULL,
    event_date      TEXT NOT NULL,
    venue           TEXT DEFAULT '',
    event_type      TEXT DEFAULT 'Wedding',
    status          TEXT DEFAULT 'Planning',
    stage           INTEGER DEFAULT 2,
    proposal_status TEXT DEFAULT 'pending',
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (client_id) REFERENCES clients(id)
);

-- ─── MILESTONES ──────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS milestones (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id       INTEGER NOT NULL,
    milestone_date TEXT NOT NULL,
    title          TEXT NOT NULL,
    status         TEXT DEFAULT 'Scheduled',
    FOREIGN KEY (event_id) REFERENCES client_events(id)
);

-- ─── CHECKLIST ITEMS ─────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS checklist_items (
    id          TEXT PRIMARY KEY,
    event_id    TEXT REFERENCES events(id) ON DELETE CASCADE,
    category    TEXT NOT NULL,
    label       TEXT NOT NULL,
    done        INTEGER NOT NULL DEFAULT 0,
    photo_url   TEXT,
    assigned_to TEXT,
    created_at  TEXT DEFAULT (datetime('now'))
);

-- ─── WAREHOUSE INVENTORY ─────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS inventory (
    id              TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    category        TEXT,
    quantity        INTEGER NOT NULL DEFAULT 0,
    unit            TEXT DEFAULT 'pcs',
    condition_val   TEXT DEFAULT 'Good' CHECK(condition_val IN ('Good','Damaged','Chipped')),
    location        TEXT,
    notes           TEXT,
    photo_url       TEXT,
    assigned_event  TEXT,
    created_at      TEXT DEFAULT (datetime('now')),
    updated_at      TEXT DEFAULT (datetime('now'))
);

-- ─── SUPPLIERS ───────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS suppliers (
    id              TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    contact         TEXT,
    phone           TEXT,
    category        TEXT,
    delivery_window TEXT,
    contract_status TEXT DEFAULT 'Pending' CHECK(contract_status IN ('Pending','Signed','Completed')),
    dp_paid         REAL NOT NULL DEFAULT 0,
    outstanding     REAL NOT NULL DEFAULT 0,
    last_order      TEXT,
    created_at      TEXT DEFAULT (datetime('now')),
    updated_at      TEXT DEFAULT (datetime('now'))
);

-- ─── QUOTATIONS ──────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS quotations (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id    TEXT REFERENCES events(id) ON DELETE SET NULL,
    package_id  TEXT NOT NULL,
    addons      TEXT DEFAULT '[]',
    discounts   TEXT DEFAULT '[]',
    subtotal    REAL NOT NULL DEFAULT 0,
    total       REAL NOT NULL DEFAULT 0,
    created_at  TEXT DEFAULT (datetime('now')),
    updated_at  TEXT DEFAULT (datetime('now'))
);

-- ─── AUDIT LOGS ──────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS audit_logs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp   TEXT DEFAULT (datetime('now')),
    staff       TEXT NOT NULL,
    role        TEXT NOT NULL,
    action      TEXT NOT NULL,
    target      TEXT,
    severity    TEXT DEFAULT 'info' CHECK(severity IN ('info','warn','danger'))
);

-- ─── ACCESS CODES ────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS access_codes (
    role    TEXT PRIMARY KEY,
    code    TEXT NOT NULL
);

-- ─── APP SETTINGS ────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS app_settings (
    key     TEXT PRIMARY KEY,
    value   TEXT
);

-- ─── CONTACT FORM LEADS ──────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS contacts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    email       TEXT NOT NULL,
    event_type  TEXT DEFAULT '',
    event_date  TEXT DEFAULT '',
    message     TEXT DEFAULT '',
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ─── CLIENT INQUIRIES ────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS inquiries (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    client_id   INTEGER NOT NULL,
    event_type  TEXT NOT NULL,
    event_date  TEXT DEFAULT '',
    venue       TEXT DEFAULT '',
    guest_count TEXT DEFAULT '',
    budget      TEXT DEFAULT '',
    notes       TEXT DEFAULT '',
    status      TEXT DEFAULT 'Pending',
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (client_id) REFERENCES clients(id)
);

-- ─── CHANGE REQUESTS ─────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS change_requests (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    client_id   INTEGER NOT NULL,
    change_type TEXT NOT NULL,
    urgency     TEXT NOT NULL DEFAULT 'Normal',
    description TEXT NOT NULL,
    status      TEXT DEFAULT 'Open',
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (client_id) REFERENCES clients(id)
);

-- ─── REVIEWS ─────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS reviews (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    client_id  INTEGER NOT NULL,
    stars      INTEGER NOT NULL CHECK (stars BETWEEN 1 AND 5),
    comment    TEXT DEFAULT '',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (client_id) REFERENCES clients(id)
);
