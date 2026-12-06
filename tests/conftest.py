import re
import pytest

from app import create_app
from app.db import get_db


@pytest.fixture()
def app(tmp_path):
    db_file = tmp_path / "test_campus.db"
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)

    flask_app = create_app(
        "testing",
        test_config={
            "DATABASE_PATH": str(db_file),
            "UPLOAD_FOLDER": str(upload_dir),
            "AUTO_SEED_DEMO": False,
        },
    )
    yield flask_app


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def seeded_app(tmp_path):
    db_file = tmp_path / "seeded_campus.db"
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)

    flask_app = create_app(
        "testing",
        test_config={
            "DATABASE_PATH": str(db_file),
            "UPLOAD_FOLDER": str(upload_dir),
            "AUTO_SEED_DEMO": True,
        },
    )
    yield flask_app


def extract_csrf_token(html_bytes: bytes) -> str:
    match = re.search(
        rb'name="_csrf_token"\s+value="([^"]+)"', html_bytes
    ) or re.search(rb'<meta name="csrf-token" content="([^"]+)"', html_bytes)
    assert match, "CSRF token not found in HTML response"
    return match.group(1).decode("utf-8")


def register_and_login(client, email, campus_id, full_name="Test Student", role="student", password="Password123"):
    page = client.get("/register")
    token = extract_csrf_token(page.data)
    resp = client.post(
        "/register",
        data={
            "_csrf_token": token,
            "full_name": full_name,
            "email": email,
            "campus_id": campus_id,
            "role": role,
            "department": "CSE-AI",
            "phone": "+91-9999988888",
            "password": password,
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    return resp
