# Smart Campus Lost & Found Platform

> **Full-Stack Campus Portal** built with **Python, Flask, SQLite, HTML5, CSS3, and Bootstrap 5** — enabling students and staff to securely report, search, match, verify, and reclaim misplaced campus items.

- **Live Deployed App (Persistent SQLite on PythonAnywhere):** https://mayank10.pythonanywhere.com/
- **Health Endpoint:** https://mayank10.pythonanywhere.com/api/health
- **GitHub Repository:** https://github.com/mayankkumar678901-hub/smart-campus-lost-and-found

---

## Project Overview

Campus lost-and-found workflows often rely on scattered WhatsApp messages or physical noticeboards. **Smart Campus Lost & Found Platform** centralizes reporting, search, smart cross-matching, claim verification, and physical handover tracking inside a clean, mobile-responsive web application backed by a relational SQLite database and REST JSON API.

### Resume Highlights Implemented in Code

- **Full-Stack Campus Web Portal:** Secure session authentication (`Student`, `Staff`, and `Campus Security Admin` roles), PBKDF2/scrypt password hashing, per-session CSRF token validation, and magic-byte verified image uploads.
- **Smart Matching Backend Algorithm:** Queries SQLite candidate records by **category**, **date range**, and **campus location**, and automatically ranks closest keyword and contextual matches at the top using weighted scoring (`0–100%`).
- **Relational SQLite Schema & REST Endpoints:** 8 normalized SQLite tables with foreign-key enforcement (`PRAGMA foreign_keys = ON`) and dedicated REST endpoints (`/api/campuses`, `/api/items`, `/api/items/<id>/matches`, `/api/items/<id>/status`, `/api/claims`, `/api/claims/<id>/verify`, `/api/stats`) alongside a responsive Bootstrap 5 + CSS3 UI.

---

## Key Features

1. **Dynamic Multi-Campus Onboarding & Isolation (`campuses`)**
   - Students can choose an existing college/campus or register their own campus inline on `/register` or `/campuses` (name, short code, city/state, security helpdesk details, and custom buildings).
   - Once registered or selected, the portal dynamically displays that campus's security desk details, buildings, recovery stats, and campus-scoped smart matches.
2. **Role-Based Campus Portal (`Student`, `Staff`, `Admin`)**
   - Register/sign in using campus email or Roll/Staff ID (`2400971520105`, etc.).
   - 1-click Demo Login accounts on `/login` for instant evaluation.
3. **Smart Matching Engine (`app/services/matching.py`)**
   - Automatically compares newly reported `lost` items against active `found` items (and vice versa) within the item's campus.
   - Multi-factor weighted ranking (`0–100%`):
     - **Keyword & Attribute Similarity (45 pts):** Stop-word filtering, singularization, field-weighted overlap (`title` 2.4x, `brand` 2.0x, `color` 1.6x, `description` 1.0x), Jaccard score, and `SequenceMatcher` fuzzy tolerance.
     - **Category Match (25 pts):** Exact category match or related category fallback.
     - **Location Proximity (15 pts):** Same building/location, same campus zone, or adjacent transit zone.
     - **Date Range Proximity (15 pts):** Linear decay across configurable date window (`±7` to `±90` days) with temporal consistency bonus.
   - Surfaces transparent match reasons (e.g., `Matched keywords: dell, charger, black`, `Same campus location: Central Library`) and alerts matching users automatically.
4. **Privacy-Preserving Claim Verification & Handover Codes**
   - Reporters can include a **Private Verification Clue** (hidden from public search and APIs, visible only to the reporter and Campus Staff/Security Admin).
   - Claimants submit proof of ownership; Staff/Security or reporters inspect claims side-by-side against the private clue on `/desk` or `/items/<id>`.
   - Approving a claim automatically issues a unique 6-character **Pickup Code** (e.g., `PKP-7X4K9B`) and updates the item status timeline (`Open` -> `Claim Pending` -> `Verified` -> `Reclaimed`).
5. **Full Audit Trail & Live REST API Explorer**
   - Every status transition is recorded in `item_status_logs` and displayed as a chronological timeline.
   - Built-in interactive API documentation page at `/api-docs` with live `GET` testing.

---

## Relational SQLite Schema (`app/schema.sql`)

| Table | Purpose |
|---|---|
| `campuses` | Registered institutions (`name`, `short_code`, `city`, `state`, `security_desk_location`, helpdesk info) |
| `users` | Campus accounts (`student`, `staff`, `admin`), unique `email` & `campus_id`, `institution_id` FK |
| `categories` | Normalized item taxonomy (Electronics, ID Cards, Keys, Bags, Wallets, Books, Apparel, Lab Gear) |
| `locations` | Per-campus buildings, zones (`Academic Zone`, `Library & Study`, `Student Hub`, etc.), and building codes |
| `items` | Campus-scoped lost/found item logs, `reference_code` (`LF-YYYY-XXXX`), `secret_clue`, status, foreign keys |
| `claims` | Ownership/discovery verification requests (`CLM-YYYY-XXXX`), `pickup_code`, verifier reference |
| `item_status_logs` | Immutable status transition history for end-to-end tracking |
| `notifications` | Automated match alerts and claim status notifications |

---

## REST API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/health` | Service, item count, and campus SQLite database health check |
| `GET` | `/api/campuses` | Search and list registered campuses with building and item counts |
| `GET` | `/api/campuses/<id>` | Get full campus details, buildings, helpdesk info, and stats |
| `POST` | `/api/campuses` | Register a new campus and populate its campus locations |
| `GET` | `/api/meta` | Campuses, categories, campus locations, and portal statistics |
| `GET` | `/api/stats` | Live recovery rate, active reports, and category breakdown (optional `institution_id`) |
| `GET` | `/api/items` | Filter items by `institution_id`, `q`, `type`, `category_id`, `location_id`, `date_from`, `date_to`, `status` |
| `POST` | `/api/items` | Log a new lost/found item (authenticated) and return immediate smart matches |
| `GET` | `/api/items/<id>` | Get item details (with `secret_clue` redaction) and status audit timeline |
| `PATCH` | `/api/items/<id>/status` | Update item lifecycle status and append audit log (authenticated) |
| `GET` | `/api/items/<id>/matches` | Run Smart Matching query across opposite-type items with score breakdown |
| `GET` | `/api/claims` | List submitted claims and claims awaiting review (authenticated) |
| `POST` | `/api/claims` | Submit an ownership/match verification claim (authenticated) |
| `PATCH` | `/api/claims/<id>/verify` | `approve`, `reject`, or `complete` handover for a claim (authenticated) |

---

## Project Structure

```text
smart-campus-lost-and-found/
├── app/
│   ├── __init__.py              # Flask app factory, context globals, error handlers
│   ├── config.py                # Dev, production, and test configurations
│   ├── db.py                    # SQLite connection helper, schema init, demo seeder
│   ├── schema.sql               # 7-table relational SQLite schema & indexes
│   ├── auth.py                  # Password hashing, session auth, CSRF protection, role checks
│   ├── services/
│   │   ├── matching.py          # Smart matching & keyword relevance ranking engine
│   │   ├── items_service.py     # Item logging, multi-filter search, image validation, stats
│   │   └── claims_service.py    # Claim workflow, verification, pickup codes, notifications
│   ├── routes/
│   │   ├── web.py               # HTML5/Jinja2 campus portal routes
│   │   └── api.py               # REST JSON API endpoints
│   ├── static/
│   │   ├── css/styles.css       # Custom CSS3 design system
│   │   └── js/app.js            # Image preview, demo login, live API & smart match client
│   └── templates/               # Responsive Bootstrap 5 templates
├── tests/                       # Pytest unit & integration tests
├── Procfile                     # Gunicorn process file
├── render.yaml                  # Render Blueprint deployment spec
├── requirements.txt             # Python dependencies
├── runtime.txt                  # Python 3.11 runtime
├── run.py                       # Local development entrypoint
└── wsgi.py                      # Production WSGI entrypoint
```

---

## Local Setup & Running Tests

```bash
# 1. Create and activate a virtual environment
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Run the automated test suite
pytest -v

# 4. Start the local development server
python run.py
```

Open `http://127.0.0.1:5000` in your browser. Sample demo accounts are automatically seeded on first launch (`AUTO_SEED_DEMO=true`):
- **Demo Student:** `aarav.demo@campus.edu` / `DemoStudent@2026`
- **Demo Staff:** `vikram.staff@campus.edu` / `DemoStaff@2026`
- **Demo Security Admin:** `desk.admin@campus.edu` / `DemoAdmin@2026`

---

## Deployment Guide (Render / PythonAnywhere)

### Option 1: Deploy Free on Render (Blueprint Included)
1. Push this repository to GitHub.
2. Sign in to [Render](https://render.com) -> **New +** -> **Blueprint** (or **Web Service**).
3. Connect your GitHub repository — Render automatically detects `render.yaml`, installs `requirements.txt`, starts Gunicorn (`wsgi:app`), and monitors `/api/health`.
4. Note: Because `AUTO_SEED_DEMO=true` is enabled, the live demo automatically initializes its SQLite schema and realistic sample records on startup.

### Option 2: Deploy Free on PythonAnywhere (Persistent SQLite)
1. Clone your GitHub repo in a PythonAnywhere Bash console and create a virtualenv with `pip install -r requirements.txt`.
2. Set the WSGI configuration file to import `app` from `wsgi.py` and set `FLASK_ENV=production` and a strong `SECRET_KEY`.

---

## Author

**Mayank Kumar**  
B.Tech, Computer Science & Engineering (Artificial Intelligence) — Galgotias College of Engineering and Technology, Greater Noida  
- GitHub: [github.com/mayankkumar678901-hub](https://github.com/mayankkumar678901-hub)  
- Email: `mayankkumar13101@gmail.com`
