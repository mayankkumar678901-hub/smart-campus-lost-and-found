from datetime import date, timedelta

from app.auth import register_user
from app.db import get_db
from app.services.items_service import create_item, search_items
from app.services.matching import find_smart_matches
from tests.conftest import register_and_login


def test_smart_matching_ranks_closest_match_highest(app):
    with app.app_context():
        db = get_db()
        u1, err1 = register_user("Reporter One", "reporter1@campus.edu", "STU001", "Password123", "student")
        u2, err2 = register_user("Reporter Two", "reporter2@campus.edu", "STF002", "Password123", "staff")
        assert err1 is None and err2 is None

        elec_id = db.execute("SELECT id FROM categories WHERE slug = 'electronics'").fetchone()["id"]
        books_id = db.execute("SELECT id FROM categories WHERE slug = 'books-stationery'").fetchone()["id"]
        lib_id = db.execute("SELECT id FROM locations WHERE building_code = 'LIB-01'").fetchone()["id"]
        gate_id = db.execute("SELECT id FROM locations WHERE building_code = 'GATE-1'").fetchone()["id"]

        today = date.today().isoformat()
        yesterday = (date.today() - timedelta(days=1)).isoformat()
        older = (date.today() - timedelta(days=20)).isoformat()

        # Lost item
        lost_item, _, err = create_item(
            db,
            u1["id"],
            {
                "report_type": "lost",
                "title": "Black Dell 65W USB-C Laptop Charger",
                "description": "Left black Dell laptop power adapter with blue strap in silent reading room.",
                "category_id": elec_id,
                "location_id": lib_id,
                "incident_date": yesterday,
                "color": "Black",
                "brand_or_model": "Dell 65W",
            },
        )
        assert err is None

        # Candidate A: exact strong match (Electronics, Central Library, close date, keywords match)
        best_found, _, err = create_item(
            db,
            u2["id"],
            {
                "report_type": "found",
                "title": "Dell USB-C Laptop Adapter Black",
                "description": "Found black Dell 65W charger with blue velcro strap near library reading desk.",
                "category_id": elec_id,
                "location_id": lib_id,
                "incident_date": today,
                "color": "Black",
                "brand_or_model": "Dell 65W",
            },
        )
        assert err is None

        # Candidate B: partial weak match (different category, different location, older date, weak overlap)
        weak_found, _, err = create_item(
            db,
            u2["id"],
            {
                "report_type": "found",
                "title": "Black Spiral Engineering Notebook",
                "description": "Found a black spiral notebook near the main gate.",
                "category_id": books_id,
                "location_id": gate_id,
                "incident_date": older,
                "color": "Black",
                "brand_or_model": "Classmate",
            },
        )
        assert err is None

        matches = find_smart_matches(db, lost_item["id"], min_score=10.0)
        assert len(matches) >= 1
        assert matches[0]["id"] == best_found["id"]
        assert matches[0]["match_score"] >= 75.0
        assert matches[0]["match_level"] == "High Match"
        if len(matches) > 1:
            assert matches[0]["match_score"] > matches[1]["match_score"]
        assert weak_found["id"] != matches[0]["id"]

        # Date window restriction should exclude the 20-day-old item when days_window=7
        narrow_matches = find_smart_matches(db, lost_item["id"], days_window=7, min_score=10.0)
        assert [m["id"] for m in narrow_matches] == [best_found["id"]]


def test_search_filters_by_category_date_range_and_location(app, client):
    register_and_login(client, "searcher@campus.edu", "STU010")
    with app.app_context():
        db = get_db()
        uid = db.execute("SELECT id FROM users WHERE email = 'searcher@campus.edu'").fetchone()["id"]
        elec_id = db.execute("SELECT id FROM categories WHERE slug = 'electronics'").fetchone()["id"]
        keys_id = db.execute("SELECT id FROM categories WHERE slug = 'keys-access'").fetchone()["id"]
        lab_id = db.execute("SELECT id FROM locations WHERE building_code = 'LAB-AI'").fetchone()["id"]
        cafe_id = db.execute("SELECT id FROM locations WHERE building_code = 'CAFE-01'").fetchone()["id"]

        create_item(
            db,
            uid,
            {
                "report_type": "lost",
                "title": "Casio fx-991ES Scientific Calculator",
                "description": "Grey scientific calculator lost after lab.",
                "category_id": elec_id,
                "location_id": lab_id,
                "incident_date": "2026-12-01",
                "brand_or_model": "Casio",
            },
        )
        create_item(
            db,
            uid,
            {
                "report_type": "lost",
                "title": "Casio Watch Strap and Hostel Keys",
                "description": "Keys dropped near food court.",
                "category_id": keys_id,
                "location_id": cafe_id,
                "incident_date": "2026-11-10",
                "brand_or_model": "Casio",
            },
        )

        # Query matching Electronics + AI Lab + Dec date range -> Calculator only
        items, total = search_items(
            db,
            query="Casio calculator",
            category_id=elec_id,
            location_id=lab_id,
            date_from="2026-11-25",
            date_to="2026-12-05",
        )
        assert total == 1
        assert items[0]["title"] == "Casio fx-991ES Scientific Calculator"
        assert items[0]["relevance_score"] > 0

        # Fuzzy typo query via API still finds Casio calculator
        api_resp = client.get("/api/items?q=Casio+calculater")
        assert api_resp.status_code == 200
        api_items = api_resp.get_json()["items"]
        assert api_items[0]["title"] == "Casio fx-991ES Scientific Calculator"
