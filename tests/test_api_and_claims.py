import io
from datetime import date

from app.db import get_db
from tests.conftest import extract_csrf_token, register_and_login


def test_rest_api_item_logging_status_and_claim_verification_flow(client, app):
    # 1. Health endpoint works unauthenticated
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.get_json()["status"] == "ok"

    # 2. Unauthenticated POST /api/items returns 401
    unauth = client.post("/api/items", json={"title": "Test"})
    assert unauth.status_code == 401

    # 3. Register Finder (Staff) and log a Found item via REST API
    register_and_login(client, "finder@campus.edu", "STF500", full_name="Finder Staff", role="staff")

    with app.app_context():
        db = get_db()
        cat_id = db.execute("SELECT id FROM categories WHERE slug = 'wallets-valuables'").fetchone()["id"]
        loc_id = db.execute("SELECT id FROM locations WHERE building_code = 'AUD-01'").fetchone()["id"]

    create_resp = client.post(
        "/api/items",
        json={
            "report_type": "found",
            "title": "Brown Leather Wallet with Metro Card",
            "description": "Found a brown leather wallet near row C of main auditorium.",
            "category_id": cat_id,
            "location_id": loc_id,
            "incident_date": date.today().isoformat(),
            "color": "Brown",
            "brand_or_model": "WildHorn",
            "secret_clue": "Contains a library slip for Mayank",
        },
    )
    assert create_resp.status_code == 201
    created_item = create_resp.get_json()["item"]
    item_id = created_item["id"]
    assert created_item["status"] == "open"
    assert len(created_item["status_logs"]) == 1

    # 4. Log out Finder, register Claimant (Student), verify secret_clue is redacted on GET
    dash = client.get("/dashboard")
    client.post("/logout", data={"_csrf_token": extract_csrf_token(dash.data)})
    register_and_login(client, "owner@campus.edu", "2400971520999", full_name="Item Owner", role="student")

    public_detail = client.get(f"/api/items/{item_id}")
    assert public_detail.status_code == 200
    item_json = public_detail.get_json()["item"]
    assert "secret_clue" not in item_json
    assert item_json["has_secret_clue"] is True

    # 5. Claimant submits verification claim via POST /api/claims
    claim_resp = client.post(
        "/api/claims",
        json={
            "item_id": item_id,
            "proof_description": "My brown WildHorn leather wallet dropped during seminar.",
            "identifying_detail": "Has my Delhi Metro card and library slip inside.",
            "contact_phone": "+91-9810001122",
        },
    )
    assert claim_resp.status_code == 201
    claim_id = claim_resp.get_json()["claim"]["id"]

    # Claimant cannot approve their own claim
    forbidden = client.patch(f"/api/claims/{claim_id}/verify", json={"action": "approve"})
    assert forbidden.status_code == 403

    # 6. Log back in as Finder (Staff) -> approve claim & confirm handover complete
    dash2 = client.get("/dashboard")
    client.post("/logout", data={"_csrf_token": extract_csrf_token(dash2.data)})
    login_page = client.get("/login")
    client.post(
        "/login",
        data={
            "_csrf_token": extract_csrf_token(login_page.data),
            "identifier": "finder@campus.edu",
            "password": "Password123",
        },
    )

    approve_resp = client.patch(
        f"/api/claims/{claim_id}/verify",
        json={"action": "approve", "reviewer_notes": "Library slip detail confirmed."},
    )
    assert approve_resp.status_code == 200
    approved_claim = approve_resp.get_json()["claim"]
    assert approved_claim["status"] == "approved"
    assert approved_claim["pickup_code"].startswith("PKP-")

    complete_resp = client.patch(
        f"/api/claims/{claim_id}/verify",
        json={"action": "complete", "reviewer_notes": "Handed over after ID check."},
    )
    assert complete_resp.status_code == 200
    assert complete_resp.get_json()["claim"]["status"] == "completed"

    final_item = client.get(f"/api/items/{item_id}").get_json()["item"]
    assert final_item["status"] == "reclaimed"
    assert [log["new_status"] for log in final_item["status_logs"]] == [
        "open",
        "claim_pending",
        "verified",
        "reclaimed",
    ]


def test_image_upload_rejects_spoofed_extension_and_accepts_png(client, app):
    register_and_login(client, "uploader@campus.edu", "STU777")
    with app.app_context():
        db = get_db()
        cat_id = db.execute("SELECT id FROM categories LIMIT 1").fetchone()["id"]
        loc_id = db.execute("SELECT id FROM locations LIMIT 1").fetchone()["id"]

    report_page = client.get("/report")
    csrf = extract_csrf_token(report_page.data)

    # Spoofed text file named evil.png should fail validation
    bad_upload = client.post(
        "/report",
        data={
            "_csrf_token": csrf,
            "report_type": "lost",
            "title": "Test Bottle",
            "description": "Steel water bottle lost in cafeteria.",
            "category_id": cat_id,
            "location_id": loc_id,
            "incident_date": date.today().isoformat(),
            "image": (io.BytesIO(b"not a real png file"), "evil.png"),
        },
        content_type="multipart/form-data",
    )
    assert bad_upload.status_code == 400
    assert b"does not appear to be a valid image" in bad_upload.data

    # Valid minimal PNG header succeeds
    png_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
    report_page2 = client.get("/report")
    csrf2 = extract_csrf_token(report_page2.data)
    good_upload = client.post(
        "/report",
        data={
            "_csrf_token": csrf2,
            "report_type": "lost",
            "title": "Blue Insulated Water Bottle",
            "description": "Blue stainless steel bottle left on lecture bench.",
            "category_id": cat_id,
            "location_id": loc_id,
            "incident_date": date.today().isoformat(),
            "image": (io.BytesIO(png_bytes), "bottle.png"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert good_upload.status_code == 200
    assert b"Blue Insulated Water Bottle" in good_upload.data


def test_seeded_demo_portal_routes(seeded_app):
    client = seeded_app.test_client()
    for path in ["/", "/search", "/login", "/register", "/api-docs", "/api/stats", "/api/items/1/matches"]:
        resp = client.get(path)
        assert resp.status_code == 200
