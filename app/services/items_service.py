import os
import sqlite3
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from flask import current_app
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

from app.auth import is_privileged
from app.services.matching import find_smart_matches, rank_search_results

VALID_REPORT_TYPES = {"lost", "found"}
VALID_STATUSES = {"open", "claim_pending", "verified", "reclaimed", "closed"}


def _is_valid_image_bytes(header: bytes) -> bool:
    """Verify magic header bytes for PNG, JPEG, or WEBP uploads."""
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return True
    if header.startswith(b"\xff\xd8\xff"):
        return True
    if len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        return True
    return False


def save_item_image(file_storage: Optional[FileStorage]) -> Tuple[Optional[str], Optional[str]]:
    """Safely validate and persist an uploaded item photo. Returns (filename, error)."""
    if not file_storage or not file_storage.filename:
        return None, None

    original_name = secure_filename(file_storage.filename)
    if "." not in original_name:
        return None, "Uploaded file must have a valid image extension (.png, .jpg, .jpeg, .webp)."

    ext = original_name.rsplit(".", 1)[1].lower()
    allowed = current_app.config.get("ALLOWED_EXTENSIONS", {"png", "jpg", "jpeg", "webp"})
    if ext not in allowed:
        return None, "Unsupported image format. Allowed formats: PNG, JPG, JPEG, WEBP."

    stream = file_storage.stream
    pos = stream.tell()
    header = stream.read(16)
    stream.seek(pos)
    if not _is_valid_image_bytes(header):
        return None, "The uploaded file does not appear to be a valid image."

    upload_dir = current_app.config["UPLOAD_FOLDER"]
    os.makedirs(upload_dir, exist_ok=True)
    stored_name = f"{uuid.uuid4().hex[:16]}.{ext}"
    file_storage.save(os.path.join(upload_dir, stored_name))
    return stored_name, None


def generate_reference_code(db: sqlite3.Connection) -> str:
    """Generate a unique human-readable item reference code like LF-2026-0009."""
    year = datetime.utcnow().year
    row = db.execute("SELECT COALESCE(MAX(id), 0) + 1 AS next_num FROM items").fetchone()
    seq = int(row["next_num"]) if row else 1
    while True:
        code = f"LF-{year}-{seq:04d}"
        exists = db.execute("SELECT 1 FROM items WHERE reference_code = ?", (code,)).fetchone()
        if not exists:
            return code
        seq += 1


def create_item(
    db: sqlite3.Connection,
    user_id: int,
    data: Dict[str, Any],
    image_file: Optional[FileStorage] = None,
) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]], Optional[str]]:
    """
    Validate and insert a lost or found item record tied to its campus,
    record its initial status history, run the smart matching algorithm,
    and notify owners of high-confidence matches.
    """
    report_type = (data.get("report_type") or "").strip().lower()
    title = (data.get("title") or "").strip()
    description = (data.get("description") or "").strip()
    location_detail = (data.get("location_detail") or "").strip()
    incident_date = (data.get("incident_date") or "").strip()
    color = (data.get("color") or "").strip()
    brand_or_model = (data.get("brand_or_model") or "").strip()
    secret_clue = (data.get("secret_clue") or "").strip()

    try:
        category_id = int(data.get("category_id") or 0)
        location_id = int(data.get("location_id") or 0)
    except (TypeError, ValueError):
        return None, [], "Invalid category or campus location selection."

    if report_type not in VALID_REPORT_TYPES:
        return None, [], "Report type must be either 'lost' or 'found'."
    if len(title) < 3:
        return None, [], "Item title must be at least 3 characters."
    if len(description) < 10:
        return None, [], "Please provide a clear description (at least 10 characters)."
    if not incident_date:
        return None, [], "Please specify the date the item was lost or found."
    try:
        datetime.strptime(incident_date[:10], "%Y-%m-%d")
    except ValueError:
        return None, [], "Incident date must be in YYYY-MM-DD format."

    cat_exists = db.execute("SELECT id FROM categories WHERE id = ?", (category_id,)).fetchone()
    loc_row = db.execute("SELECT id, campus_id FROM locations WHERE id = ?", (location_id,)).fetchone()
    if not cat_exists or not loc_row:
        return None, [], "Selected category or location does not exist."

    institution_id = data.get("institution_id")
    if institution_id:
        try:
            institution_id = int(institution_id)
        except (TypeError, ValueError):
            institution_id = loc_row["campus_id"]
    else:
        institution_id = loc_row["campus_id"]

    image_path, img_err = save_item_image(image_file)
    if img_err:
        return None, [], img_err

    ref_code = generate_reference_code(db)
    cur = db.execute(
        """
        INSERT INTO items (
            reference_code, user_id, institution_id, report_type, title, description,
            category_id, location_id, location_detail, incident_date,
            color, brand_or_model, secret_clue, image_path, status
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'open')
        """,
        (
            ref_code,
            user_id,
            institution_id,
            report_type,
            title,
            description,
            category_id,
            location_id,
            location_detail,
            incident_date[:10],
            color,
            brand_or_model,
            secret_clue,
            image_path,
        ),
    )
    item_id = cur.lastrowid

    db.execute(
        """
        INSERT INTO item_status_logs (item_id, changed_by, old_status, new_status, note)
        VALUES (?, ?, NULL, 'open', ?)
        """,
        (item_id, user_id, f"{report_type.capitalize()} item logged ({ref_code})"),
    )

    matches = find_smart_matches(db, item_id=item_id, min_score=45.0, limit=5)

    for match in matches:
        if match["match_score"] >= 65.0 and match["user_id"] != user_id:
            db.execute(
                """
                INSERT INTO notifications (user_id, item_id, title, message)
                VALUES (?, ?, ?, ?)
                """,
                (
                    match["user_id"],
                    match["id"],
                    f"Possible Match Alert ({ref_code})",
                    f"A new {report_type} report '{title}' scored {match['match_score']}% match against your item '{match['title']}'.",
                ),
            )

    db.commit()
    created = get_item_detail(db, item_id, viewer={"id": user_id, "role": "student"})
    return created, matches, None


def search_items(
    db: sqlite3.Connection,
    query: str = "",
    report_type: Optional[str] = None,
    category_id: Optional[int] = None,
    location_id: Optional[int] = None,
    institution_id: Optional[int] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    status: Optional[str] = None,
    sort: str = "smart",
    limit: int = 50,
    offset: int = 0,
) -> Tuple[List[Dict[str, Any]], int]:
    """
    Query items from SQLite filtered by campus, report type, category, date range,
    location, and status. Ranks closest keyword matches at the top when q is provided.
    """
    sql = """
        SELECT i.id, i.reference_code, i.user_id, i.institution_id, i.report_type,
               i.title, i.description, i.category_id, i.location_id, i.location_detail,
               i.incident_date, i.color, i.brand_or_model, i.image_path, i.status,
               i.matched_item_id, i.created_at, i.updated_at,
               c.name AS category_name, c.slug AS category_slug, c.icon AS category_icon,
               l.name AS location_name, l.zone AS location_zone, l.building_code AS location_code,
               ca.name AS institution_name, ca.short_code AS institution_code,
               u.full_name AS reporter_name, u.role AS reporter_role
        FROM items i
        JOIN categories c ON c.id = i.category_id
        JOIN locations l ON l.id = i.location_id
        JOIN campuses ca ON ca.id = i.institution_id
        JOIN users u ON u.id = i.user_id
        WHERE 1 = 1
    """
    params: List[Any] = []

    if institution_id:
        sql += " AND i.institution_id = ?"
        params.append(institution_id)
    if report_type in VALID_REPORT_TYPES:
        sql += " AND i.report_type = ?"
        params.append(report_type)
    if category_id:
        sql += " AND i.category_id = ?"
        params.append(category_id)
    if location_id:
        sql += " AND i.location_id = ?"
        params.append(location_id)
    if date_from:
        sql += " AND i.incident_date >= ?"
        params.append(date_from[:10])
    if date_to:
        sql += " AND i.incident_date <= ?"
        params.append(date_to[:10])
    if status in VALID_STATUSES:
        sql += " AND i.status = ?"
        params.append(status)

    sql += " ORDER BY i.incident_date DESC, i.created_at DESC"
    rows = db.execute(sql, params).fetchall()

    q_clean = (query or "").strip()
    if q_clean:
        ranked = rank_search_results(
            rows,
            query=q_clean,
            target_category_id=category_id,
            target_location_id=location_id,
        )
        if sort == "newest":
            ranked.sort(key=lambda x: (x["incident_date"], x["created_at"]), reverse=True)
        total = len(ranked)
        return ranked[offset : offset + limit], total

    items = [dict(r) for r in rows]
    total = len(items)
    return items[offset : offset + limit], total


def get_item_detail(
    db: sqlite3.Connection,
    item_id: int,
    viewer: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """Fetch full item metadata, campus info, status audit timeline, and redaction-aware clue."""
    row = db.execute(
        """
        SELECT i.*,
               c.name AS category_name, c.slug AS category_slug, c.icon AS category_icon,
               l.name AS location_name, l.zone AS location_zone, l.building_code AS location_code,
               ca.name AS institution_name, ca.short_code AS institution_code,
               ca.city AS institution_city, ca.security_desk_location,
               ca.helpdesk_email, ca.helpdesk_phone,
               u.full_name AS reporter_name, u.role AS reporter_role, u.department AS reporter_department
        FROM items i
        JOIN categories c ON c.id = i.category_id
        JOIN locations l ON l.id = i.location_id
        JOIN campuses ca ON ca.id = i.institution_id
        JOIN users u ON u.id = i.user_id
        WHERE i.id = ?
        """,
        (item_id,),
    ).fetchone()
    if not row:
        return None

    item = dict(row)
    can_see_secret = bool(
        viewer and (viewer.get("id") == item["user_id"] or is_privileged(viewer))
    )
    if not can_see_secret:
        item["has_secret_clue"] = bool(item.get("secret_clue"))
        item.pop("secret_clue", None)
    else:
        item["has_secret_clue"] = bool(item.get("secret_clue"))

    logs = db.execute(
        """
        SELECT sl.id, sl.old_status, sl.new_status, sl.note, sl.created_at,
               u.full_name AS actor_name, u.role AS actor_role
        FROM item_status_logs sl
        LEFT JOIN users u ON u.id = sl.changed_by
        WHERE sl.item_id = ?
        ORDER BY sl.created_at ASC, sl.id ASC
        """,
        (item_id,),
    ).fetchall()
    item["status_logs"] = [dict(log) for log in logs]
    return item


def update_item_status(
    db: sqlite3.Connection,
    item_id: int,
    actor: Dict[str, Any],
    new_status: str,
    note: str = "",
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Update item status with ownership/role check and audit trail logging."""
    new_status = (new_status or "").strip().lower()
    if new_status not in VALID_STATUSES:
        return None, f"Invalid status '{new_status}'."

    row = db.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
    if not row:
        return None, "Item not found."

    if row["user_id"] != actor["id"] and not is_privileged(actor):
        return None, "Only the reporter or campus staff/admin can update item status."

    old_status = row["status"]
    if old_status == new_status:
        return get_item_detail(db, item_id, viewer=actor), None

    db.execute(
        """
        UPDATE items
        SET status = ?, updated_at = datetime('now')
        WHERE id = ?
        """,
        (new_status, item_id),
    )
    db.execute(
        """
        INSERT INTO item_status_logs (item_id, changed_by, old_status, new_status, note)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            item_id,
            actor["id"],
            old_status,
            new_status,
            note.strip() or f"Status updated from {old_status} to {new_status}",
        ),
    )
    db.commit()
    return get_item_detail(db, item_id, viewer=actor), None


def get_portal_stats(db: sqlite3.Connection, institution_id: Optional[int] = None) -> Dict[str, Any]:
    """Compute live portal metrics scoped to a campus (or all campuses when None)."""
    where_clause = "WHERE institution_id = ?" if institution_id else ""
    params: Tuple[Any, ...] = (institution_id,) if institution_id else ()

    summary = db.execute(
        f"""
        SELECT
            COUNT(*) AS total_items,
            SUM(CASE WHEN report_type = 'lost' THEN 1 ELSE 0 END) AS lost_count,
            SUM(CASE WHEN report_type = 'found' THEN 1 ELSE 0 END) AS found_count,
            SUM(CASE WHEN status = 'open' THEN 1 ELSE 0 END) AS open_count,
            SUM(CASE WHEN status = 'claim_pending' THEN 1 ELSE 0 END) AS claim_pending_count,
            SUM(CASE WHEN status IN ('verified', 'reclaimed') THEN 1 ELSE 0 END) AS resolved_count
        FROM items
        {where_clause}
        """,
        params,
    ).fetchone()

    if institution_id:
        pending_claims = db.execute(
            """
            SELECT COUNT(*) AS cnt
            FROM claims c
            JOIN items i ON i.id = c.item_id
            WHERE c.status = 'pending' AND i.institution_id = ?
            """,
            (institution_id,),
        ).fetchone()["cnt"]
    else:
        pending_claims = db.execute(
            "SELECT COUNT(*) AS cnt FROM claims WHERE status = 'pending'"
        ).fetchone()["cnt"]

    total = summary["total_items"] or 0
    resolved = summary["resolved_count"] or 0
    recovery_rate = round((resolved / total) * 100, 1) if total > 0 else 0.0

    if institution_id:
        by_category = db.execute(
            """
            SELECT c.id, c.name, c.slug, c.icon, COUNT(i.id) AS item_count
            FROM categories c
            LEFT JOIN items i ON i.category_id = c.id AND i.institution_id = ?
            GROUP BY c.id
            ORDER BY item_count DESC, c.name ASC
            """,
            (institution_id,),
        ).fetchall()
    else:
        by_category = db.execute(
            """
            SELECT c.id, c.name, c.slug, c.icon, COUNT(i.id) AS item_count
            FROM categories c
            LEFT JOIN items i ON i.category_id = c.id
            GROUP BY c.id
            ORDER BY item_count DESC, c.name ASC
            """
        ).fetchall()

    return {
        "institution_id": institution_id,
        "total_items": total,
        "lost_count": summary["lost_count"] or 0,
        "found_count": summary["found_count"] or 0,
        "open_count": summary["open_count"] or 0,
        "claim_pending_count": summary["claim_pending_count"] or 0,
        "resolved_count": resolved,
        "pending_claims": pending_claims,
        "recovery_rate": recovery_rate,
        "by_category": [dict(r) for r in by_category],
    }
