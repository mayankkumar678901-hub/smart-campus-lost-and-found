import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

from app.db import STANDARD_FALLBACK_LOCATIONS


def _derive_short_code(name: str) -> str:
    """Generate a concise uppercase short code from a campus name."""
    words = [w for w in re.findall(r"[A-Za-z0-9]+", name) if len(w) > 1]
    if not words:
        return "CMP"
    if len(words) == 1:
        return words[0][:6].upper()
    skip = {"of", "and", "for", "the", "in", "at"}
    initials = "".join(w[0].upper() for w in words if w.lower() not in skip)
    return (initials or words[0][:4].upper())[:8]


def list_campuses(db: sqlite3.Connection, query: str = "") -> List[Dict[str, Any]]:
    """List campuses with location & active item counts, optionally filtered by query."""
    sql = """
        SELECT c.*,
               (SELECT COUNT(*) FROM locations l WHERE l.campus_id = c.id) AS location_count,
               (SELECT COUNT(*) FROM items i WHERE i.institution_id = c.id) AS item_count
        FROM campuses c
        WHERE 1 = 1
    """
    params: List[Any] = []
    q = (query or "").strip()
    if q:
        like = f"%{q}%"
        sql += " AND (c.name LIKE ? OR c.short_code LIKE ? OR c.city LIKE ? OR c.state LIKE ?)"
        params.extend([like, like, like, like])
    sql += " ORDER BY item_count DESC, c.name ASC"
    return [dict(r) for r in db.execute(sql, params).fetchall()]


def get_campus_detail(db: sqlite3.Connection, campus_id: int) -> Optional[Dict[str, Any]]:
    """Fetch a campus record along with its buildings/locations and summary counts."""
    row = db.execute(
        """
        SELECT c.*,
               (SELECT COUNT(*) FROM items i WHERE i.institution_id = c.id) AS item_count,
               (SELECT COUNT(*) FROM users u WHERE u.institution_id = c.id) AS member_count
        FROM campuses c
        WHERE c.id = ?
        """,
        (campus_id,),
    ).fetchone()
    if not row:
        return None

    campus = dict(row)
    locs = db.execute(
        "SELECT * FROM locations WHERE campus_id = ? ORDER BY id ASC",
        (campus_id,),
    ).fetchall()
    campus["locations"] = [dict(loc) for loc in locs]
    campus["location_count"] = len(campus["locations"])
    return campus


def get_default_campus(db: sqlite3.Connection) -> Optional[Dict[str, Any]]:
    """Return the first configured campus."""
    row = db.execute("SELECT id FROM campuses ORDER BY id ASC LIMIT 1").fetchone()
    if not row:
        return None
    return get_campus_detail(db, row["id"])


def resolve_active_campus(
    db: sqlite3.Connection,
    user: Optional[Dict[str, Any]] = None,
    session_campus_id: Optional[int] = None,
) -> Optional[Dict[str, Any]]:
    """Resolve the active campus from session selection, logged-in user, or default campus."""
    if session_campus_id:
        campus = get_campus_detail(db, int(session_campus_id))
        if campus:
            return campus
    if user and user.get("institution_id"):
        campus = get_campus_detail(db, int(user["institution_id"]))
        if campus:
            return campus
    return get_default_campus(db)


def create_campus(
    db: sqlite3.Connection,
    data: Dict[str, Any],
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """
    Create a new campus entry and automatically populate its campus locations
    (from custom comma-separated buildings or standard campus zones).
    """
    name = (data.get("name") or data.get("campus_name") or "").strip()
    if len(name) < 3:
        return None, "Campus / College name must be at least 3 characters."

    existing = db.execute(
        "SELECT id FROM campuses WHERE lower(name) = lower(?)",
        (name,),
    ).fetchone()
    if existing:
        return get_campus_detail(db, existing["id"]), None

    short_code = (data.get("short_code") or "").strip().upper() or _derive_short_code(name)
    city = (data.get("city") or "").strip()
    state = (data.get("state") or "").strip()
    campus_type = (data.get("campus_type") or "University / College").strip()
    security_desk = (
        data.get("security_desk_location") or "Main Security Gate & Lost Property Office"
    ).strip()
    helpdesk_email = (data.get("helpdesk_email") or "").strip()
    helpdesk_phone = (data.get("helpdesk_phone") or "").strip()

    cur = db.execute(
        """
        INSERT INTO campuses (
            name, short_code, city, state, campus_type,
            security_desk_location, helpdesk_email, helpdesk_phone
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            name,
            short_code,
            city,
            state,
            campus_type,
            security_desk,
            helpdesk_email,
            helpdesk_phone,
        ),
    )
    campus_id = cur.lastrowid

    raw_locations = data.get("custom_locations") or ""
    if isinstance(raw_locations, list):
        custom_names = [str(x).strip() for x in raw_locations if str(x).strip()]
    else:
        custom_names = [x.strip() for x in str(raw_locations).split(",") if x.strip()]

    if custom_names:
        for idx, loc_name in enumerate(custom_names, start=1):
            db.execute(
                """
                INSERT OR IGNORE INTO locations (campus_id, name, zone, building_code, description)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    campus_id,
                    loc_name,
                    "Campus Zone",
                    f"{short_code[:4]}-{idx}",
                    f"{loc_name} at {name}",
                ),
            )
        # Ensure at least a Security Gate exists if user entered only 1 custom building
        if len(custom_names) == 1:
            db.execute(
                """
                INSERT OR IGNORE INTO locations (campus_id, name, zone, building_code, description)
                VALUES (?, 'Main Security Gate', 'Transit & Gate', ?, 'Campus main entry and security desk')
                """,
                (campus_id, f"{short_code[:4]}-G1"),
            )
    else:
        for loc_name, zone, code, desc in STANDARD_FALLBACK_LOCATIONS:
            db.execute(
                """
                INSERT OR IGNORE INTO locations (campus_id, name, zone, building_code, description)
                VALUES (?, ?, ?, ?, ?)
                """,
                (campus_id, loc_name, zone, f"{short_code[:3]}-{code}", desc),
            )

    db.commit()
    return get_campus_detail(db, campus_id), None


def assign_user_campus(db: sqlite3.Connection, user_id: int, institution_id: int) -> Optional[Dict[str, Any]]:
    """Update a user's affiliated campus and return that campus detail."""
    campus = get_campus_detail(db, institution_id)
    if not campus:
        return None
    db.execute(
        "UPDATE users SET institution_id = ? WHERE id = ?",
        (institution_id, user_id),
    )
    db.commit()
    return campus
