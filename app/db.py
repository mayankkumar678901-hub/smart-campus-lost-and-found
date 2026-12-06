import os
import sqlite3
from datetime import date, timedelta
from flask import current_app, g
from werkzeug.security import generate_password_hash


DEFAULT_CATEGORIES = [
    ("Electronics", "electronics", "bi-laptop", "Laptops, phones, earbuds, chargers, smartwatches, calculators"),
    ("ID Cards & Documents", "id-documents", "bi-person-badge", "Student IDs, library cards, admit cards, notebooks, files"),
    ("Keys & Access Cards", "keys-access", "bi-key", "Hostel keys, bike keys, keychains, lab RFID cards"),
    ("Bags & Backpacks", "bags-backpacks", "bi-backpack", "Backpacks, laptop sleeves, tote bags, pencil pouches"),
    ("Wallets & Valuables", "wallets-valuables", "bi-wallet2", "Wallets, purses, watches, spectacles, cash envelopes"),
    ("Books & Stationery", "books-stationery", "bi-book", "Textbooks, lab manuals, drawing instruments, journals"),
    ("Bottles & Apparel", "bottles-apparel", "bi-cup-straw", "Water bottles, hoodies, jackets, umbrellas, caps"),
    ("Sports & Lab Gear", "sports-lab-gear", "bi-tools", "Lab coats, safety goggles, sports kits, USB drives"),
]

DEFAULT_CAMPUSES = [
    {
        "name": "Galgotias College of Engineering and Technology",
        "short_code": "GCET",
        "city": "Greater Noida",
        "state": "Uttar Pradesh",
        "campus_type": "Engineering & AI Campus",
        "security_desk_location": "Main Security Gate & Block A Lost Property Office",
        "helpdesk_email": "lostfound@gcet.campus.edu",
        "helpdesk_phone": "+91-120-4370000",
        "locations": [
            ("Academic Block A", "Academic Zone", "BLK-A", "CSE, AI & Data Science classrooms and lecture halls"),
            ("Academic Block B", "Academic Zone", "BLK-B", "ECE, IT & core engineering tutorial rooms"),
            ("Academic Block C", "Academic Zone", "BLK-C", "First-year lecture halls and seminar rooms"),
            ("Central Library", "Library & Study", "LIB-01", "Reading halls, digital library, and issue counter"),
            ("Innovation & AI Lab", "Academic Zone", "LAB-AI", "Computer labs, project studios, and incubation wing"),
            ("Main Cafeteria & Food Court", "Student Hub", "CAFE-01", "Campus canteen, seating area, and coffee kiosks"),
            ("Auditorium & Seminar Hall", "Student Hub", "AUD-01", "Main auditorium, foyer, and cultural event lobby"),
            ("Sports Complex & Ground", "Sports & Outdoors", "SPT-01", "Basketball court, cricket ground, and indoor games room"),
            ("Hostel Block (Boys & Girls)", "Residential Zone", "HST-01", "Hostel common rooms, mess entrance, and corridors"),
            ("Main Security Gate & Parking", "Transit & Gate", "GATE-1", "Main campus entry gate, security desk, and parking lot"),
        ],
    },
    {
        "name": "Bennett University",
        "short_code": "BU",
        "city": "Greater Noida",
        "state": "Uttar Pradesh",
        "campus_type": "Private Research University",
        "security_desk_location": "N-Block Ground Floor Student Helpdesk & Security",
        "helpdesk_email": "lostfound@bennett.campus.edu",
        "helpdesk_phone": "+91-120-7199300",
        "locations": [
            ("Academic Block N", "Academic Zone", "N-BLK", "Main lecture halls and computer labs"),
            ("Learning Resource Centre (Library)", "Library & Study", "LRC-01", "Quiet reading zones and study pods"),
            ("M-Block Engineering Wing", "Academic Zone", "M-BLK", "Robotics, AI and electronics labs"),
            ("Tuck Shop & Dining Hall", "Student Hub", "DIN-01", "Campus food court and central dining"),
            ("Sports Arena & Courts", "Sports & Outdoors", "SPT-BU", "Indoor sports hall and outdoor courts"),
            ("Hostel Towers & Main Gate", "Residential Zone", "GATE-BU", "Student hostels and main security gate"),
        ],
    },
    {
        "name": "Sharda University",
        "short_code": "SU",
        "city": "Greater Noida",
        "state": "Uttar Pradesh",
        "campus_type": "Multidisciplinary University",
        "security_desk_location": "Block 1 Central Security Control Room",
        "helpdesk_email": "lostfound@sharda.campus.edu",
        "helpdesk_phone": "+91-120-4570000",
        "locations": [
            ("Block 1 Engineering & Tech", "Academic Zone", "SU-B1", "Engineering classrooms and laboratories"),
            ("Block 3 Sciences & Research", "Academic Zone", "SU-B3", "Research labs and seminar halls"),
            ("Vivekananda Central Library", "Library & Study", "SU-LIB", "Reading room and digital reference center"),
            ("Campus Food Court & Nescafe", "Student Hub", "SU-FC", "Student cafeteria and lawn"),
            ("Main Campus Gate 2", "Transit & Gate", "SU-G2", "Visitor reception and parking zone"),
        ],
    },
    {
        "name": "Delhi Technological University",
        "short_code": "DTU",
        "city": "New Delhi",
        "state": "Delhi",
        "campus_type": "Technical University",
        "security_desk_location": "Admin Block Security & Estate Office",
        "helpdesk_email": "lostfound@dtu.campus.edu",
        "helpdesk_phone": "+91-11-27871018",
        "locations": [
            ("SPS Academic Block", "Academic Zone", "DTU-SPS", "Lecture halls and tutorial blocks"),
            ("DTU Central Library", "Library & Study", "DTU-LIB", "Main reading halls and archive section"),
            ("B.R. Ambedkar Auditorium", "Student Hub", "DTU-AUD", "Main auditorium and convention lobby"),
            ("MechC & Campus Canteen", "Student Hub", "DTU-CAN", "Student canteen and common hangouts"),
            ("DTU Sports Complex", "Sports & Outdoors", "DTU-SPT", "Athletic track and indoor courts"),
            ("Main Gate Security Office", "Transit & Gate", "DTU-G1", "Main campus entry and security post"),
        ],
    },
    {
        "name": "KIET Group of Institutions",
        "short_code": "KIET",
        "city": "Ghaziabad",
        "state": "Uttar Pradesh",
        "campus_type": "Engineering Institute",
        "security_desk_location": "Admin Block Lost & Found Helpdesk",
        "helpdesk_email": "lostfound@kiet.campus.edu",
        "helpdesk_phone": "+91-120-2675314",
        "locations": [
            ("Aryabhatta Block", "Academic Zone", "KIET-A", "CSE and AI department classrooms"),
            ("C.V. Raman Block", "Academic Zone", "KIET-R", "Labs and tutorial rooms"),
            ("KIET Central Library", "Library & Study", "KIET-L", "Reading halls and digital hub"),
            ("Central Cafeteria", "Student Hub", "KIET-C", "Food court and student lawn"),
            ("Main Gate & Parking", "Transit & Gate", "KIET-G", "Campus security checkpoint"),
        ],
    },
]

STANDARD_FALLBACK_LOCATIONS = [
    ("Main Academic Block", "Academic Zone", "BLK-1", "Primary classrooms and lecture halls"),
    ("Central Library", "Library & Study", "LIB-01", "Reading rooms and library desk"),
    ("Computer & Science Labs", "Academic Zone", "LAB-01", "Campus laboratories and project rooms"),
    ("Campus Cafeteria", "Student Hub", "CAFE-1", "Dining hall, canteen, and food kiosks"),
    ("Auditorium / Seminar Hall", "Student Hub", "AUD-01", "Events hall and lobby"),
    ("Hostel & Residential Zone", "Residential Zone", "HST-01", "Student hostels and mess corridors"),
    ("Sports Ground & Complex", "Sports & Outdoors", "SPT-01", "Playgrounds and indoor sports area"),
    ("Main Security Gate", "Transit & Gate", "GATE-1", "Entry gate, parking, and security desk"),
]


def get_db() -> sqlite3.Connection:
    """Return a request-scoped SQLite connection with row factory and foreign keys enabled."""
    if "db" not in g:
        db_path = current_app.config["DATABASE_PATH"]
        parent_dir = os.path.dirname(db_path)
        if parent_dir:
            os.makedirs(parent_dir, exist_ok=True)
        conn = sqlite3.connect(db_path, detect_types=sqlite3.PARSE_DECLTYPES)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        g.db = conn
    return g.db


def close_db(exception=None) -> None:
    """Close the request-scoped SQLite connection."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


def _schema_needs_reset(db: sqlite3.Connection) -> bool:
    """Detect older pre-multi-campus local DBs so schema stays consistent."""
    has_campuses = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='campuses'"
    ).fetchone()
    has_items = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='items'"
    ).fetchone()
    if has_items and not has_campuses:
        return True
    if has_items:
        cols = {row["name"] for row in db.execute("PRAGMA table_info(items)").fetchall()}
        if "institution_id" not in cols:
            return True
    return False


def init_db(seed_demo: bool = False) -> None:
    """Create schema tables/indexes and populate reference campuses, categories, locations, and optional demo records."""
    db = get_db()
    if _schema_needs_reset(db):
        db.execute("PRAGMA foreign_keys = OFF;")
        for tbl in [
            "notifications",
            "item_status_logs",
            "claims",
            "items",
            "locations",
            "categories",
            "users",
            "campuses",
        ]:
            db.execute(f"DROP TABLE IF EXISTS {tbl};")
        db.execute("PRAGMA foreign_keys = ON;")

    schema_path = os.path.join(os.path.dirname(__file__), "schema.sql")
    with open(schema_path, "r", encoding="utf-8") as f:
        db.executescript(f.read())

    seed_reference_data(db)
    if seed_demo:
        seed_demo_data(db)
    db.commit()


def seed_reference_data(db: sqlite3.Connection) -> None:
    """Idempotently populate item categories, campuses, and per-campus locations."""
    for name, slug, icon, desc in DEFAULT_CATEGORIES:
        db.execute(
            """
            INSERT OR IGNORE INTO categories (name, slug, icon, description)
            VALUES (?, ?, ?, ?)
            """,
            (name, slug, icon, desc),
        )

    for campus in DEFAULT_CAMPUSES:
        db.execute(
            """
            INSERT OR IGNORE INTO campuses (
                name, short_code, city, state, campus_type,
                security_desk_location, helpdesk_email, helpdesk_phone
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                campus["name"],
                campus["short_code"],
                campus["city"],
                campus["state"],
                campus["campus_type"],
                campus["security_desk_location"],
                campus["helpdesk_email"],
                campus["helpdesk_phone"],
            ),
        )
        campus_row = db.execute(
            "SELECT id FROM campuses WHERE name = ?", (campus["name"],)
        ).fetchone()
        campus_id = campus_row["id"]
        for loc_name, zone, code, desc in campus["locations"]:
            db.execute(
                """
                INSERT OR IGNORE INTO locations (campus_id, name, zone, building_code, description)
                VALUES (?, ?, ?, ?, ?)
                """,
                (campus_id, loc_name, zone, code, desc),
            )


def seed_demo_data(db: sqlite3.Connection) -> None:
    """Populate realistic demo users, lost/found item pairs across campuses, status history, and claims when empty."""
    user_count = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    if user_count > 0:
        return

    campuses = {
        row["short_code"]: row["id"]
        for row in db.execute("SELECT id, short_code FROM campuses").fetchall()
    }
    gcet_id = campuses["GCET"]
    bu_id = campuses["BU"]
    dtu_id = campuses["DTU"]

    demo_users = [
        (
            "Mayank Kumar",
            "mayank.student@campus.edu",
            "2400971520105",
            gcet_id,
            "student",
            "CSE (Artificial Intelligence)",
            "+91-9675357312",
            generate_password_hash("Student@123"),
        ),
        (
            "Ananya Sharma",
            "ananya.student@campus.edu",
            "2400971520042",
            gcet_id,
            "student",
            "Computer Science & Engineering",
            "+91-9811223344",
            generate_password_hash("Student@123"),
        ),
        (
            "Prof. Rajesh Verma",
            "rajesh.staff@campus.edu",
            "STF-CSE-108",
            gcet_id,
            "staff",
            "Department of CSE (AI)",
            "+91-9876543210",
            generate_password_hash("Staff@123"),
        ),
        (
            "Campus Security Desk",
            "security.admin@campus.edu",
            "ADM-SEC-001",
            gcet_id,
            "admin",
            "Central Security & Lost Property Office",
            "+91-9000112233",
            generate_password_hash("Admin@123"),
        ),
        (
            "Rohan Mehta",
            "rohan.dtu@campus.edu",
            "DTU-2K24-CS-112",
            dtu_id,
            "student",
            "Computer Engineering",
            "+91-9818001122",
            generate_password_hash("Student@123"),
        ),
        (
            "Sneha Kapoor",
            "sneha.bennett@campus.edu",
            "BU-E24CSE098",
            bu_id,
            "student",
            "School of CS Engineering",
            "+91-9899007766",
            generate_password_hash("Student@123"),
        ),
    ]

    db.executemany(
        """
        INSERT INTO users (full_name, email, campus_id, institution_id, role, department, phone, password_hash)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        demo_users,
    )

    users = {
        row["email"]: row["id"]
        for row in db.execute("SELECT id, email FROM users").fetchall()
    }
    cats = {
        row["slug"]: row["id"]
        for row in db.execute("SELECT id, slug FROM categories").fetchall()
    }
    locs = {
        (row["campus_id"], row["building_code"]): row["id"]
        for row in db.execute("SELECT id, campus_id, building_code FROM locations").fetchall()
    }

    today = date.today()
    d = lambda offset: (today - timedelta(days=offset)).isoformat()

    demo_items = [
        # GCET Pair 1: Black Dell 65W Laptop Charger
        (
            "LF-2026-0001",
            users["mayank.student@campus.edu"],
            gcet_id,
            "lost",
            "Black Dell 65W USB-C Laptop Charger",
            "Left my black Dell 65W Type-C laptop adapter wrapped with a blue velcro strap near the second-floor charging desk.",
            cats["electronics"],
            locs[(gcet_id, "LIB-01")],
            "2nd Floor Silent Reading Wing, Table 14",
            d(2),
            "Black",
            "Dell 65W USB-C",
            "Has a small silver initials sticker MK near the plug",
            "open",
        ),
        (
            "LF-2026-0002",
            users["rajesh.staff@campus.edu"],
            gcet_id,
            "found",
            "Dell USB-C Laptop Power Adapter (Black)",
            "Found a black Dell laptop charger with a blue cable tie plugged in at the Central Library 2nd floor study desk.",
            cats["electronics"],
            locs[(gcet_id, "LIB-01")],
            "2nd Floor Reading Room",
            d(1),
            "Black",
            "Dell 65W Type-C",
            "Blue velcro wrap and tiny silver sticker MK on adapter",
            "open",
        ),
        # GCET Pair 2: Casio Scientific Calculator
        (
            "LF-2026-0003",
            users["ananya.student@campus.edu"],
            gcet_id,
            "lost",
            "Casio fx-991ES Plus Scientific Calculator",
            "Misplaced my grey Casio fx-991ES scientific calculator after the Data Structures lab session.",
            cats["electronics"],
            locs[(gcet_id, "LAB-AI")],
            "AI Lab Room 304",
            d(3),
            "Silver / Grey",
            "Casio fx-991ES Plus",
            "Name Ananya written inside the sliding cover",
            "claim_pending",
        ),
        (
            "LF-2026-0004",
            users["security.admin@campus.edu"],
            gcet_id,
            "found",
            "Casio Scientific Calculator with Slide Case",
            "Turned in by lab attendant from Academic Block A / AI Lab corridor after afternoon practical.",
            cats["electronics"],
            locs[(gcet_id, "LAB-AI")],
            "Outside Room 304",
            d(2),
            "Grey",
            "Casio fx-991ES",
            "Student first name written with blue marker inside lid",
            "claim_pending",
        ),
        # GCET Item 5: Student ID Card
        (
            "LF-2026-0005",
            users["ananya.student@campus.edu"],
            gcet_id,
            "found",
            "GCET Student ID Card with Red Lanyard",
            "Picked up a B.Tech CSE student identity card on a red campus lanyard near the cafeteria billing counter.",
            cats["id-documents"],
            locs[(gcet_id, "CAFE-01")],
            "Near Beverage Counter",
            d(1),
            "Red / White",
            "College ID Badge",
            "Roll number ending in 087 on card",
            "open",
        ),
        # GCET Item 6: Lost Blue boAt Airdopes
        (
            "LF-2026-0006",
            users["mayank.student@campus.edu"],
            gcet_id,
            "lost",
            "Navy Blue boAt Airdopes 141 Charging Case",
            "Dropped my navy blue wireless earbuds charging case somewhere near Academic Block A staircase.",
            cats["electronics"],
            locs[(gcet_id, "BLK-A")],
            "Ground Floor Main Staircase",
            d(4),
            "Navy Blue",
            "boAt Airdopes 141",
            "Tiny scratch on hinge and single left earbud inside",
            "open",
        ),
        # GCET Item 7: Reclaimed Bottle
        (
            "LF-2026-0007",
            users["rajesh.staff@campus.edu"],
            gcet_id,
            "found",
            "Matte Black Milton Thermosteel Bottle 1L",
            "Found a 1-liter matte black insulated Milton bottle left behind after the seminar.",
            cats["bottles-apparel"],
            locs[(gcet_id, "AUD-01")],
            "Row G Seat 12",
            d(6),
            "Matte Black",
            "Milton Thermosteel",
            "Green campus hackathon sticker at the base",
            "reclaimed",
        ),
        # GCET Item 8: Lost Keys
        (
            "LF-2026-0008",
            users["ananya.student@campus.edu"],
            gcet_id,
            "lost",
            "Hostel Room Key Bunch with Leather Keychain",
            "Lost two brass hostel keys attached to a brown leather keychain near the Sports Complex.",
            cats["keys-access"],
            locs[(gcet_id, "SPT-01")],
            "Basketball Court Bleachers",
            d(2),
            "Brown / Brass",
            "2 Keys + Keyring",
            "Key tag stamped B-214",
            "open",
        ),
        # DTU Demo Item
        (
            "LF-2026-0009",
            users["rohan.dtu@campus.edu"],
            dtu_id,
            "lost",
            "Apple AirPods Pro 2 Case (White)",
            "Misplaced my white AirPods Pro charging case near the DTU Central Library entrance desk.",
            cats["electronics"],
            locs[(dtu_id, "DTU-LIB")],
            "Ground Floor Bag Counter",
            d(1),
            "White",
            "Apple AirPods Pro",
            "Clear silicone cover with Batman sticker",
            "open",
        ),
        # Bennett University Demo Item
        (
            "LF-2026-0010",
            users["sneha.bennett@campus.edu"],
            bu_id,
            "found",
            "HP Pavilion Laptop Sleeve (Charcoal Grey)",
            "Found a charcoal grey 15.6-inch HP laptop sleeve with spiral notebook inside at Learning Resource Centre.",
            cats["bags-backpacks"],
            locs[(bu_id, "LRC-01")],
            "Study Pod 4",
            d(1),
            "Charcoal Grey",
            "HP 15.6 Sleeve",
            "Spiral notebook inside has Linear Algebra notes",
            "open",
        ),
    ]

    for row in demo_items:
        cur = db.execute(
            """
            INSERT INTO items (
                reference_code, user_id, institution_id, report_type, title, description,
                category_id, location_id, location_detail, incident_date,
                color, brand_or_model, secret_clue, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            row,
        )
        item_id = cur.lastrowid
        status = row[-1]
        db.execute(
            """
            INSERT INTO item_status_logs (item_id, changed_by, old_status, new_status, note)
            VALUES (?, ?, NULL, 'open', 'Initial report logged on campus portal')
            """,
            (item_id, row[1]),
        )
        if status == "claim_pending":
            db.execute(
                """
                INSERT INTO item_status_logs (item_id, changed_by, old_status, new_status, note)
                VALUES (?, ?, 'open', 'claim_pending', 'Claim submitted and queued for verification')
                """,
                (item_id, users["ananya.student@campus.edu"]),
            )
        elif status == "reclaimed":
            db.execute(
                """
                INSERT INTO item_status_logs (item_id, changed_by, old_status, new_status, note)
                VALUES (?, ?, 'open', 'verified', 'Ownership verified by Campus Security Desk')
                """,
                (item_id, users["security.admin@campus.edu"]),
            )
            db.execute(
                """
                INSERT INTO item_status_logs (item_id, changed_by, old_status, new_status, note)
                VALUES (?, ?, 'verified', 'reclaimed', 'Item handed over to verified owner')
                """,
                (item_id, users["security.admin@campus.edu"]),
            )

    calc_found_id = db.execute(
        "SELECT id FROM items WHERE reference_code = 'LF-2026-0004'"
    ).fetchone()["id"]
    db.execute(
        """
        INSERT INTO claims (
            claim_code, item_id, claimant_id, proof_description,
            identifying_detail, contact_phone, status
        ) VALUES (?, ?, ?, ?, ?, ?, 'pending')
        """,
        (
            "CLM-2026-0001",
            calc_found_id,
            users["ananya.student@campus.edu"],
            "This is my Casio fx-991ES Plus calculator left after Thursday DSA lab.",
            "My first name 'Ananya' is written inside the sliding cover in blue pen.",
            "+91-9811223344",
        ),
    )

    dell_lost_id = db.execute(
        "SELECT id FROM items WHERE reference_code = 'LF-2026-0001'"
    ).fetchone()["id"]
    db.execute(
        """
        INSERT INTO notifications (user_id, item_id, title, message)
        VALUES (?, ?, ?, ?)
        """,
        (
            users["mayank.student@campus.edu"],
            dell_lost_id,
            "High-Confidence Match Found (LF-2026-0002)",
            "A found Dell USB-C Laptop Power Adapter at Central Library matches your lost charger report.",
        ),
    )
