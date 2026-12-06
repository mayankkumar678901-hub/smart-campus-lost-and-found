from datetime import date

from app.db import get_db
from app.services.items_service import create_item
from app.services.matching import find_smart_matches
from tests.conftest import extract_csrf_token


def test_student_registers_new_campus_and_loads_campus_details(client, app):
    reg_page = client.get("/register")
    csrf = extract_csrf_token(reg_page.data)

    resp = client.post(
        "/register",
        data={
            "_csrf_token": csrf,
            "full_name": "Arjun Nair",
            "role": "student",
            "email": "arjun@amity.edu",
            "campus_id": "AMITY-2026-044",
            "department": "B.Tech CSE",
            "phone": "+91-9871112233",
            "campus_mode": "new",
            "new_campus_name": "Amity University Noida",
            "new_campus_code": "AMITY",
            "new_campus_city": "Noida",
            "new_campus_state": "Uttar Pradesh",
            "new_campus_desk": "E-Block Security Desk",
            "new_campus_phone": "+91-120-2445252",
            "new_campus_locations": "E1 Block, Central Library, H-Block Cafeteria",
            "password": "Password123",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"Amity University Noida" in resp.data
    assert b"AMITY" in resp.data
    assert b"E-Block Security Desk" in resp.data
    assert b"E1 Block" in resp.data

    # Home page & Report page dynamically reflect Amity University Noida and its buildings
    home = client.get("/")
    assert home.status_code == 200
    assert b"Amity University Noida" in home.data
    assert b"H-Block Cafeteria" in home.data

    report = client.get("/report")
    assert report.status_code == 200
    assert b"Amity University Noida" in report.data
    assert b"E1 Block" in report.data


def test_campus_directory_api_and_cross_campus_isolation(client, app):
    # API lists seeded campuses
    list_resp = client.get("/api/campuses")
    assert list_resp.status_code == 200
    campuses = list_resp.get_json()["campuses"]
    assert len(campuses) >= 5

    # Create a new campus via API
    post_resp = client.post(
        "/api/campuses",
        json={
            "name": "National Institute of Technology Delhi",
            "short_code": "NITD",
            "city": "New Delhi",
            "state": "Delhi",
            "security_desk_location": "Admin Block Helpdesk",
            "custom_locations": "Academic Block, Mini Auditorium",
        },
    )
    assert post_resp.status_code == 201
    nitd = post_resp.get_json()["campus"]
    assert nitd["short_code"] == "NITD"
    assert len(nitd["locations"]) == 2

    # Verify smart matching isolates items by campus
    with app.app_context():
        db = get_db()
        gcet_id = db.execute("SELECT id FROM campuses WHERE short_code = 'GCET'").fetchone()["id"]
        dtu_id = db.execute("SELECT id FROM campuses WHERE short_code = 'DTU'").fetchone()["id"]
        elec_id = db.execute("SELECT id FROM categories WHERE slug = 'electronics'").fetchone()["id"]
        gcet_loc = db.execute("SELECT id FROM locations WHERE campus_id = ? LIMIT 1", (gcet_id,)).fetchone()["id"]
        dtu_loc = db.execute("SELECT id FROM locations WHERE campus_id = ? LIMIT 1", (dtu_id,)).fetchone()["id"]

        db.execute(
            "INSERT INTO users (full_name, email, campus_id, institution_id, password_hash) VALUES (?, ?, ?, ?, ?)",
            ("U1", "u1@gcet.edu", "GCET01", gcet_id, "hash"),
        )
        db.execute(
            "INSERT INTO users (full_name, email, campus_id, institution_id, password_hash) VALUES (?, ?, ?, ?, ?)",
            ("U2", "u2@dtu.edu", "DTU01", dtu_id, "hash"),
        )
        u1 = db.execute("SELECT id FROM users WHERE email = 'u1@gcet.edu'").fetchone()["id"]
        u2 = db.execute("SELECT id FROM users WHERE email = 'u2@dtu.edu'").fetchone()["id"]

        lost_gcet, _, _ = create_item(
            db,
            u1,
            {
                "report_type": "lost",
                "institution_id": gcet_id,
                "title": "Silver MacBook Air Charger",
                "description": "Lost silver Apple MacBook USB-C charger.",
                "category_id": elec_id,
                "location_id": gcet_loc,
                "incident_date": date.today().isoformat(),
            },
        )
        found_dtu, _, _ = create_item(
            db,
            u2,
            {
                "report_type": "found",
                "institution_id": dtu_id,
                "title": "Silver MacBook Air Charger",
                "description": "Found silver Apple MacBook USB-C charger.",
                "category_id": elec_id,
                "location_id": dtu_loc,
                "incident_date": date.today().isoformat(),
            },
        )

        # Should not cross-match GCET lost item with DTU found item by default
        matches = find_smart_matches(db, lost_gcet["id"], min_score=10.0)
        assert all(m["id"] != found_dtu["id"] for m in matches)

    # Campus selector switches active campus view
    camp_page = client.get("/campuses")
    csrf = extract_csrf_token(camp_page.data)
    switch_resp = client.post(
        "/campuses/select",
        data={"_csrf_token": csrf, "institution_id": nitd["id"], "next": "/"},
        follow_redirects=True,
    )
    assert switch_resp.status_code == 200
    assert b"National Institute of Technology Delhi" in switch_resp.data
    assert b"Admin Block Helpdesk" in switch_resp.data
