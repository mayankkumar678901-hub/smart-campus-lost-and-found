from app.db import get_db
from tests.conftest import extract_csrf_token, register_and_login


def test_relational_schema_and_seed_taxonomy(app):
    with app.app_context():
        db = get_db()
        tables = {
            row["name"]
            for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert {
            "users",
            "categories",
            "locations",
            "items",
            "claims",
            "item_status_logs",
            "notifications",
        }.issubset(tables)

        fk_enabled = db.execute("PRAGMA foreign_keys").fetchone()[0]
        assert fk_enabled == 1

        assert db.execute("SELECT COUNT(*) FROM categories").fetchone()[0] >= 8
        assert db.execute("SELECT COUNT(*) FROM locations").fetchone()[0] >= 8


def test_registration_login_and_csrf_protection(client):
    # CSRF rejection when token omitted
    bad_resp = client.post(
        "/register",
        data={
            "full_name": "No CSRF",
            "email": "nocsrf@campus.edu",
            "campus_id": "2400999",
            "password": "Password123",
        },
    )
    assert bad_resp.status_code == 400

    # Valid registration logs user in
    resp = register_and_login(
        client,
        email="student1@campus.edu",
        campus_id="2400971520105",
        full_name="Mayank Kumar",
    )
    assert b"Welcome, Mayank Kumar" in resp.data

    # Sign out and sign back in with Campus ID
    dash = client.get("/dashboard")
    csrf = extract_csrf_token(dash.data)
    out = client.post("/logout", data={"_csrf_token": csrf}, follow_redirects=True)
    assert b"signed out" in out.data

    login_page = client.get("/login")
    login_csrf = extract_csrf_token(login_page.data)
    login_resp = client.post(
        "/login",
        data={
            "_csrf_token": login_csrf,
            "identifier": "2400971520105",
            "password": "Password123",
        },
        follow_redirects=True,
    )
    assert login_resp.status_code == 200
    assert b"Welcome, Mayank Kumar" in login_resp.data


def test_staff_desk_access_control(client):
    register_and_login(client, "stu@campus.edu", "STU1001", role="student")
    denied = client.get("/desk", follow_redirects=True)
    assert b"Only campus staff or security admins" in denied.data
