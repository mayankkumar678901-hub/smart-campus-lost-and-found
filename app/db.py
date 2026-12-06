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

DEFAULT_LOCATIONS = [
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


def init_db(seed_demo: bool = False) -> None:
    """Create schema tables/indexes and populate reference categories, locations, and optional demo records."""
    db = get_db()
    schema_path = os.path.join(os.path.dirname(__file__), "schema.sql")
    with open(schema_path, "r", encoding="utf-8") as f:
        db.executescript(f.read())

    seed_reference_data(db)
    if seed_demo:
        seed_demo_data(db)
    db.commit()


def seed_reference_data(db: sqlite3.Connection) -> None:
    """Idempotently populate campus categories and locations."""
    for name, slug, icon, desc in DEFAULT_CATEGORIES:
        db.execute(
            """
            INSERT OR IGNORE INTO categories (name, slug, icon, description)
            VALUES (?, ?, ?, ?)
            """,
            (name, slug, icon, desc),
        )

    for name, zone, code, desc in DEFAULT_LOCATIONS:
        db.execute(
            """
            INSERT OR IGNORE INTO locations (name, zone, building_code, description)
            VALUES (?, ?, ?, ?)
            """,
            (name, zone, code, desc),
        )


def seed_demo_data(db: sqlite3.Connection) -> None:
    """Populate realistic demo users, lost/found item pairs, status history, and claims when empty."""
    user_count = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    if user_count > 0:
        return

    demo_users = [
        (
            "Mayank Kumar",
            "mayank.student@campus.edu",
            "2400971520105",
            "student",
            "CSE (Artificial Intelligence)",
            "+91-9675357312",
            generate_password_hash("Student@123"),
        ),
        (
            "Ananya Sharma",
            "ananya.student@campus.edu",
            "2400971520042",
            "student",
            "Computer Science & Engineering",
            "+91-9811223344",
            generate_password_hash("Student@123"),
        ),
        (
            "Prof. Rajesh Verma",
            "rajesh.staff@campus.edu",
            "STF-CSE-108",
            "staff",
            "Department of CSE (AI)",
            "+91-9876543210",
            generate_password_hash("Staff@123"),
        ),
        (
            "Campus Security Desk",
            "security.admin@campus.edu",
            "ADM-SEC-001",
            "admin",
            "Central Security & Lost Property Office",
            "+91-9000112233",
            generate_password_hash("Admin@123"),
        ),
    ]

    db.executemany(
        """
        INSERT INTO users (full_name, email, campus_id, role, department, phone, password_hash)
        VALUES (?, ?, ?, ?, ?, ?, ?)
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
        row["building_code"]: row["id"]
        for row in db.execute("SELECT id, building_code FROM locations").fetchall()
    }

    today = date.today()
    d = lambda offset: (today - timedelta(days=offset)).isoformat()

    demo_items = [
        # Pair 1: Black Dell 65W Laptop Charger (high smart match)
        (
            "LF-2026-0001",
            users["mayank.student@campus.edu"],
            "lost",
            "Black Dell 65W USB-C Laptop Charger",
            "Left my black Dell 65W Type-C laptop adapter wrapped with a blue velcro strap near the second-floor charging desk.",
            cats["electronics"],
            locs["LIB-01"],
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
            "found",
            "Dell USB-C Laptop Power Adapter (Black)",
            "Found a black Dell laptop charger with a blue cable tie plugged in at the Central Library 2nd floor study desk.",
            cats["electronics"],
            locs["LIB-01"],
            "2nd Floor Reading Room",
            d(1),
            "Black",
            "Dell 65W Type-C",
            "Blue velcro wrap and tiny silver sticker MK on adapter",
            "open",
        ),
        # Pair 2: Casio Scientific Calculator (location + keyword match)
        (
            "LF-2026-0003",
            users["ananya.student@campus.edu"],
            "lost",
            "Casio fx-991ES Plus Scientific Calculator",
            "Misplaced my grey Casio fx-991ES scientific calculator after the Data Structures lab session.",
            cats["electronics"],
            locs["LAB-AI"],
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
            "found",
            "Casio Scientific Calculator with Slide Case",
            "Turned in by lab attendant from Academic Block A / AI Lab corridor after afternoon practical.",
            cats["electronics"],
            locs["LAB-AI"],
            "Outside Room 304",
            d(2),
            "Grey",
            "Casio fx-991ES",
            "Student first name written with blue marker inside lid",
            "claim_pending",
        ),
        # Pair 3: Student ID Card
        (
            "LF-2026-0005",
            users["ananya.student@campus.edu"],
            "found",
            "GCET Student ID Card with Red Lanyard",
            "Picked up a B.Tech CSE student identity card on a red campus lanyard near the cafeteria billing counter.",
            cats["id-documents"],
            locs["CAFE-01"],
            "Near Beverage Counter",
            d(1),
            "Red / White",
            "College ID Badge",
            "Roll number ending in 087 on card",
            "open",
        ),
        # Item 6: Lost Blue Boat Airdopes
        (
            "LF-2026-0006",
            users["mayank.student@campus.edu"],
            "lost",
            "Navy Blue boAt Airdopes 141 Charging Case",
            "Dropped my navy blue wireless earbuds charging case somewhere near Academic Block A staircase.",
            cats["electronics"],
            locs["BLK-A"],
            "Ground Floor Main Staircase",
            d(4),
            "Navy Blue",
            "boAt Airdopes 141",
            "Tiny scratch on hinge and single left earbud inside",
            "open",
        ),
        # Item 7: Found Steel Water Bottle (reclaimed example)
        (
            "LF-2026-0007",
            users["rajesh.staff@campus.edu"],
            "found",
            "Matte Black Milton Thermosteel Bottle 1L",
            "Found a 1-liter matte black insulated Milton bottle left behind after the seminar.",
            cats["bottles-apparel"],
            locs["AUD-01"],
            "Row G Seat 12",
            d(6),
            "Matte Black",
            "Milton Thermosteel",
            "Green campus hackathon sticker at the base",
            "reclaimed",
        ),
        # Item 8: Lost Keys
        (
            "LF-2026-0008",
            users["ananya.student@campus.edu"],
            "lost",
            "Hostel Room Key Bunch with Leather Keychain",
            "Lost two brass hostel keys attached to a brown leather keychain near the Sports Complex.",
            cats["keys-access"],
            locs["SPT-01"],
            "Basketball Court Bleachers",
            d(2),
            "Brown / Brass",
            "2 Keys + Keyring",
            "Key tag stamped B-214",
            "open",
        ),
    ]

    for row in demo_items:
        cur = db.execute(
            """
            INSERT INTO items (
                reference_code, user_id, report_type, title, description,
                category_id, location_id, location_detail, incident_date,
                color, brand_or_model, secret_clue, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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

    # Seed one pending claim on LF-2026-0004 so the Verification Desk has a live demo claim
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

    # Seed a smart match notification for Mayank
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
