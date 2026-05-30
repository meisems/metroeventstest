# Metro Events — Unified Flask App

A complete event management platform combining:
- **Landing Page** — public-facing marketing site with contact form
- **Client Portal** — client login, event tracking, inquiries, change requests, reviews
- **Admin Dashboard API** — JWT-secured REST API for staff (CRM, checklist, inventory, suppliers, quotations, audit)

## Tech Stack
- Python 3.11 + Flask 3
- SQLite (via WAL mode for concurrency)
- JWT (flask-jwt-extended) for Admin API
- Session-based auth for Client Portal
- Gunicorn for production

---

## Project Structure

```
metro_events/
├── app.py            # Unified Flask application
├── db.py             # SQLite connection helper
├── schema.sql        # Unified database schema
├── seed.py           # Initial data seeder (admin + staff)
├── requirements.txt
├── Procfile          # For Render / Heroku
├── render.yaml       # Render deploy config
├── build.sh          # Render build script
└── templates/
    ├── base.html
    ├── landing.html
    ├── auth.html
    └── dashboard.html
```

---

## Local Development

```bash
# 1. Clone and install
pip install -r requirements.txt

# 2. Seed the database
python seed.py

# 3. Run
python app.py
# → http://localhost:5000
```

---

## Deploy to Render

### Option A — render.yaml (recommended)
1. Push this repo to GitHub
2. Go to https://dashboard.render.com → New → Blueprint
3. Connect your repo — Render will auto-detect `render.yaml`
4. Set Build Command: `bash build.sh`
5. Deploy

### Option B — Manual Web Service
| Setting        | Value                                              |
|----------------|----------------------------------------------------|
| Runtime        | Python 3                                           |
| Build Command  | `pip install -r requirements.txt && python seed.py`|
| Start Command  | `gunicorn app:app --workers 2 --bind 0.0.0.0:$PORT`|
| Disk (required)| Mount at `/opt/render/project/src`, 1 GB           |

**Required Environment Variables:**

| Key           | Value                        |
|---------------|------------------------------|
| `JWT_SECRET`  | (generate a random string)   |
| `SECRET_KEY`  | (generate a random string)   |
| `DATABASE_URL`| `/opt/render/project/src/metro_events.db` |

> ⚠️ The Disk is required to persist the SQLite file across deploys.

---

## Default Credentials

### Admin API
```
Username    : admin
Password    : Admin@2025
Access Code : admin123
```

### Staff Accounts
| Username    | Password     | Role        | Access Code  |
|-------------|--------------|-------------|--------------|
| mdelacruz   | Coord@2025   | coordinator | coord123     |
| jreyes      | Design@2025  | designer    | design123    |
| asantos     | Ware@2025    | warehouse   | ware123      |

> ⚠️ Change all passwords and access codes immediately after first deploy!

---

## Routes

### Public
| Route          | Description                  |
|----------------|------------------------------|
| `GET /`        | Landing page                 |
| `POST /contact`| Contact form submission      |

### Client Portal (session auth)
| Route                    | Description            |
|--------------------------|------------------------|
| `GET /auth`              | Login / Register page  |
| `POST /auth/login`       | Client login           |
| `POST /auth/register`    | Client registration    |
| `GET /logout`            | Logout                 |
| `GET /dashboard`         | Client dashboard       |
| `POST /dashboard/inquire`| Submit new inquiry     |
| `POST /dashboard/change` | Submit change request  |
| `POST /dashboard/review` | Submit review          |
| `POST /dashboard/profile`| Update profile         |
| `POST /dashboard/approve`| Approve proposal       |

### Admin API (JWT — `Authorization: Bearer <token>`)
| Route                              | Description              |
|------------------------------------|--------------------------|
| `POST /api/auth/login`             | Admin/staff login        |
| `GET /api/auth/me`                 | Get current user         |
| `GET /api/dashboard`               | Dashboard summary        |
| `GET/POST /api/events`             | List / create events     |
| `GET/PUT/DELETE /api/events/<id>`  | Get / update / delete    |
| `POST /api/events/<id>/advance-stage` | Advance CRM stage     |
| `GET/POST /api/staff`              | List / create staff      |
| `GET/PUT/DELETE /api/staff/<id>`   | Staff CRUD               |
| `GET/POST /api/checklist/<eid>`    | Event checklist          |
| `PUT/DELETE /api/checklist/<eid>/items/<iid>` | Checklist item |
| `GET/POST /api/inventory`          | Warehouse inventory      |
| `GET/PUT/DELETE /api/inventory/<id>` | Inventory item         |
| `GET/POST /api/suppliers`          | Suppliers                |
| `GET/PUT/DELETE /api/suppliers/<id>` | Supplier CRUD          |
| `GET/POST /api/quotations`         | Quotations               |
| `GET/PUT/DELETE /api/quotations/<id>` | Quotation CRUD        |
| `GET /api/contacts`                | Contact form leads       |
| `GET /api/inquiries`               | Client inquiries         |
| `GET /api/change-requests`         | Change requests          |
| `GET /api/reviews`                 | Client reviews           |
| `GET/POST/DELETE /api/audit`       | Audit logs               |
| `GET/PUT /api/settings/access-codes` | Access codes           |
| `GET/PUT /api/settings`            | App settings             |
| `GET /api/health`                  | Health check             |
