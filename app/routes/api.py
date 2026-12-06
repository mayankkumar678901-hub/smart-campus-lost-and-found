from flask import Blueprint, jsonify, request

from app.auth import api_login_required, get_current_user, is_privileged
from app.db import get_db
from app.services.campus_service import create_campus, get_campus_detail, list_campuses
from app.services.claims_service import list_claims_for_user, submit_claim, verify_claim
from app.services.items_service import (
    create_item,
    get_item_detail,
    get_portal_stats,
    search_items,
    update_item_status,
)
from app.services.matching import find_smart_matches

api_bp = Blueprint("api", __name__, url_prefix="/api")


def _parse_int(value):
    if value in (None, "", "all"):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


@api_bp.route("/health", methods=["GET"])
def health():
    """Health check verifying Flask runtime and SQLite database connectivity."""
    db = get_db()
    item_count = db.execute("SELECT COUNT(*) FROM items").fetchone()[0]
    campus_count = db.execute("SELECT COUNT(*) FROM campuses").fetchone()[0]
    return jsonify(
        {
            "status": "ok",
            "database": "sqlite",
            "items_logged": item_count,
            "campuses_registered": campus_count,
        }
    ), 200


@api_bp.route("/campuses", methods=["GET", "POST"])
def campuses_collection():
    """GET: Search/list registered campuses. POST: Register a new campus with its buildings."""
    db = get_db()
    if request.method == "GET":
        q = request.args.get("q", "")
        campuses = list_campuses(db, query=q)
        return jsonify({"campuses": campuses, "count": len(campuses)}), 200

    payload = request.get_json(silent=True) or request.form.to_dict() or {}
    campus, error = create_campus(db, payload)
    if error:
        return jsonify({"error": error}), 400
    return jsonify({"campus": campus}), 201


@api_bp.route("/campuses/<int:campus_id>", methods=["GET"])
def campus_detail(campus_id: int):
    """Return full details, buildings/locations, and stats for a specific campus."""
    db = get_db()
    campus = get_campus_detail(db, campus_id)
    if not campus:
        return jsonify({"error": "Campus not found."}), 404
    campus["stats"] = get_portal_stats(db, institution_id=campus_id)
    return jsonify({"campus": campus}), 200


@api_bp.route("/meta", methods=["GET"])
def meta():
    """Return categories, campuses, campus-filtered locations, and statistics."""
    db = get_db()
    institution_id = _parse_int(request.args.get("institution_id"))
    categories = [dict(r) for r in db.execute("SELECT * FROM categories ORDER BY id").fetchall()]
    if institution_id:
        locations = [
            dict(r)
            for r in db.execute(
                "SELECT * FROM locations WHERE campus_id = ? ORDER BY id",
                (institution_id,),
            ).fetchall()
        ]
    else:
        locations = [dict(r) for r in db.execute("SELECT * FROM locations ORDER BY id").fetchall()]
    campuses = list_campuses(db)
    stats = get_portal_stats(db, institution_id=institution_id)
    return jsonify(
        {
            "campuses": campuses,
            "categories": categories,
            "locations": locations,
            "stats": stats,
        }
    ), 200


@api_bp.route("/stats", methods=["GET"])
def stats():
    """Return live portal statistics optionally scoped to a campus."""
    institution_id = _parse_int(request.args.get("institution_id"))
    return jsonify(get_portal_stats(get_db(), institution_id=institution_id)), 200


@api_bp.route("/items", methods=["GET", "POST"])
def items_collection():
    """GET: Search & rank campus items. POST: Log a new lost or found item."""
    db = get_db()
    if request.method == "GET":
        limit = min(_parse_int(request.args.get("limit")) or 50, 100)
        offset = max(_parse_int(request.args.get("offset")) or 0, 0)
        items, total = search_items(
            db,
            query=request.args.get("q", ""),
            report_type=request.args.get("type") or request.args.get("report_type"),
            category_id=_parse_int(request.args.get("category_id")),
            location_id=_parse_int(request.args.get("location_id")),
            institution_id=_parse_int(request.args.get("institution_id")),
            date_from=request.args.get("date_from"),
            date_to=request.args.get("date_to"),
            status=request.args.get("status"),
            sort=request.args.get("sort", "smart"),
            limit=limit,
            offset=offset,
        )
        return jsonify({"items": items, "total": total, "limit": limit, "offset": offset}), 200

    user = get_current_user()
    if not user:
        return jsonify({"error": "Authentication required to log an item."}), 401

    payload = request.get_json(silent=True) if request.is_json else request.form.to_dict()
    if "institution_id" not in (payload or {}) and user.get("institution_id"):
        payload["institution_id"] = user["institution_id"]
    image_file = request.files.get("image") if request.files else None
    item, matches, error = create_item(db, user["id"], payload or {}, image_file=image_file)
    if error:
        return jsonify({"error": error}), 400

    return jsonify({"item": item, "smart_matches": matches}), 201


@api_bp.route("/items/<int:item_id>", methods=["GET"])
def item_detail(item_id: int):
    """Fetch item metadata, status history timeline, and smart matches."""
    db = get_db()
    viewer = get_current_user()
    item = get_item_detail(db, item_id, viewer=viewer)
    if not item:
        return jsonify({"error": "Item not found."}), 404

    matches = find_smart_matches(db, item_id=item_id, min_score=25.0, limit=5)
    return jsonify({"item": item, "smart_matches": matches}), 200


@api_bp.route("/items/<int:item_id>/matches", methods=["GET"])
def item_matches(item_id: int):
    """
    Query SQLite records by category, date range, and location, automatically ranking
    closest keyword and contextual matches at the top.
    """
    db = get_db()
    exists = db.execute("SELECT id FROM items WHERE id = ?", (item_id,)).fetchone()
    if not exists:
        return jsonify({"error": "Source item not found."}), 404

    days_window = _parse_int(request.args.get("days_window"))
    if days_window is None:
        days_window = 30
    try:
        min_score = float(request.args.get("min_score", 20.0))
    except (TypeError, ValueError):
        min_score = 20.0
    limit = min(_parse_int(request.args.get("limit")) or 8, 25)

    matches = find_smart_matches(
        db,
        item_id=item_id,
        category_id=_parse_int(request.args.get("category_id")),
        location_id=_parse_int(request.args.get("location_id")),
        date_from=request.args.get("date_from"),
        date_to=request.args.get("date_to"),
        days_window=max(1, days_window),
        min_score=min_score,
        limit=limit,
    )
    return jsonify({"source_item_id": item_id, "count": len(matches), "matches": matches}), 200


@api_bp.route("/items/<int:item_id>/status", methods=["PATCH"])
@api_login_required
def item_status_update(item_id: int):
    """Update item lifecycle status and append audit entry."""
    user = get_current_user()
    payload = request.get_json(silent=True) or request.form.to_dict() or {}
    item, error = update_item_status(
        get_db(),
        item_id=item_id,
        actor=user,
        new_status=payload.get("status", ""),
        note=payload.get("note", ""),
    )
    if error:
        status_code = 404 if "not found" in error.lower() else 400
        if "only the reporter" in error.lower():
            status_code = 403
        return jsonify({"error": error}), status_code

    return jsonify({"item": item}), 200


@api_bp.route("/claims", methods=["GET", "POST"])
@api_login_required
def claims_collection():
    """GET: List claims relevant to the user. POST: Submit an ownership/match verification claim."""
    db = get_db()
    user = get_current_user()

    if request.method == "GET":
        return jsonify(list_claims_for_user(db, user)), 200

    payload = request.get_json(silent=True) or request.form.to_dict() or {}
    item_id = _parse_int(payload.get("item_id"))
    if not item_id:
        return jsonify({"error": "Valid item_id is required."}), 400

    claim, error = submit_claim(
        db,
        item_id=item_id,
        claimant=user,
        proof_description=payload.get("proof_description", ""),
        identifying_detail=payload.get("identifying_detail", ""),
        contact_phone=payload.get("contact_phone", ""),
    )
    if error:
        status_code = 404 if "not found" in error.lower() else 400
        return jsonify({"error": error}), status_code

    if not is_privileged(user) and claim["item_owner_id"] != user["id"]:
        claim.pop("item_secret_clue", None)

    return jsonify({"claim": claim}), 201


@api_bp.route("/claims/<int:claim_id>/verify", methods=["PATCH", "POST"])
@api_login_required
def claim_verify(claim_id: int):
    """Approve, reject, or complete physical handover for a verification claim."""
    user = get_current_user()
    payload = request.get_json(silent=True) or request.form.to_dict() or {}
    claim, error = verify_claim(
        get_db(),
        claim_id=claim_id,
        reviewer=user,
        action=payload.get("action", ""),
        reviewer_notes=payload.get("reviewer_notes", ""),
    )
    if error:
        status_code = 404 if "not found" in error.lower() else 400
        if "only the item reporter" in error.lower() or "cannot verify your own" in error.lower():
            status_code = 403
        return jsonify({"error": error}), status_code

    return jsonify({"claim": claim}), 200


@api_bp.route("/notifications/read", methods=["POST"])
@api_login_required
def mark_notifications_read():
    """Mark all unread notifications for the authenticated user as read."""
    user = get_current_user()
    db = get_db()
    db.execute("UPDATE notifications SET is_read = 1 WHERE user_id = ?", (user["id"],))
    db.commit()
    return jsonify({"status": "ok"}), 200
