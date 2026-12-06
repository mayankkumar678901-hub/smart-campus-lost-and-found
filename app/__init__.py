import os
from flask import Flask, jsonify, render_template, request, session

from app.auth import get_csrf_token, get_current_user, is_privileged
from app.config import CONFIG_MAP
from app.db import close_db, get_db, init_db
from app.routes.api import api_bp
from app.routes.web import web_bp
from app.services.campus_service import list_campuses, resolve_active_campus

STATUS_META = {
    "open": {"label": "Open", "badge": "primary", "icon": "bi-broadcast"},
    "claim_pending": {"label": "Claim Pending", "badge": "warning", "icon": "bi-hourglass-split"},
    "verified": {"label": "Verified", "badge": "info", "icon": "bi-patch-check-fill"},
    "reclaimed": {"label": "Reclaimed", "badge": "success", "icon": "bi-check-circle-fill"},
    "closed": {"label": "Closed", "badge": "secondary", "icon": "bi-archive"},
}


def create_app(config_name: str = None, test_config: dict = None) -> Flask:
    """Create and configure the Smart Campus Lost & Found Flask application."""
    env_name = config_name or os.environ.get("FLASK_ENV", "development")
    config_cls = CONFIG_MAP.get(env_name, CONFIG_MAP["development"])

    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_cls)
    if test_config:
        app.config.update(test_config)

    os.makedirs(app.config["INSTANCE_DIR"], exist_ok=True)
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    app.teardown_appcontext(close_db)
    app.register_blueprint(web_bp)
    app.register_blueprint(api_bp)

    @app.context_processor
    def inject_globals():
        db = get_db()
        user = get_current_user()
        unread_count = 0
        if user:
            row = db.execute(
                "SELECT COUNT(*) AS cnt FROM notifications WHERE user_id = ? AND is_read = 0",
                (user["id"],),
            ).fetchone()
            unread_count = row["cnt"] if row else 0

        active_campus = resolve_active_campus(
            db,
            user=user,
            session_campus_id=session.get("active_campus_id"),
        )
        all_campuses = list_campuses(db)

        return {
            "current_user": user,
            "is_privileged_user": is_privileged(user),
            "csrf_token": get_csrf_token,
            "unread_notifications": unread_count,
            "active_campus": active_campus,
            "all_campuses": all_campuses,
            "campus_name": active_campus["name"] if active_campus else app.config["CAMPUS_NAME"],
            "campus_short": (
                f"{active_campus['short_code']} Campus Portal"
                if active_campus
                else app.config["CAMPUS_SHORT"]
            ),
            "status_meta": STATUS_META,
        }

    @app.errorhandler(404)
    def not_found(err):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Endpoint or resource not found."}), 404
        return render_template("errors/404.html"), 404

    @app.errorhandler(413)
    def file_too_large(err):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Uploaded image exceeds 5 MB limit."}), 413
        return render_template("errors/500.html", message="Uploaded image exceeds the 5 MB size limit."), 413

    @app.errorhandler(500)
    def internal_error(err):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Unexpected server error."}), 500
        return render_template("errors/500.html", message="Something went wrong on our end."), 500

    with app.app_context():
        init_db(seed_demo=bool(app.config.get("AUTO_SEED_DEMO", False)))

    return app
