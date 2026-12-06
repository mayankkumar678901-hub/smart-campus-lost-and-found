import os
from datetime import timedelta


class Config:
    """Base application configuration."""

    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-smart-campus-lost-found-change-in-prod")
    CAMPUS_NAME = os.environ.get("CAMPUS_NAME", "Smart Campus Lost & Found")
    CAMPUS_SHORT = os.environ.get("CAMPUS_SHORT", "GCET Campus Portal")
    AUTO_SEED_DEMO = os.environ.get("AUTO_SEED_DEMO", "true").lower() in ("1", "true", "yes")

    BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    INSTANCE_DIR = os.path.join(BASE_DIR, "instance")
    DATABASE_PATH = os.environ.get("DATABASE_PATH") or os.path.join(
        INSTANCE_DIR, "campus_lost_found.db"
    )
    UPLOAD_FOLDER = os.environ.get("UPLOAD_FOLDER") or os.path.join(
        INSTANCE_DIR, "uploads"
    )

    MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # 5 MB max upload
    ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "false").lower() == "true"
    PERMANENT_SESSION_LIFETIME = timedelta(days=7)

    TESTING = False


class DevelopmentConfig(Config):
    DEBUG = True


class ProductionConfig(Config):
    DEBUG = False


class TestingConfig(Config):
    TESTING = True
    AUTO_SEED_DEMO = False
    SECRET_KEY = "test-secret-key"


CONFIG_MAP = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
    "testing": TestingConfig,
}
