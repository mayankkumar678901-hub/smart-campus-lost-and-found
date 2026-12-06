import secrets
import sqlite3
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from app.auth import is_privileged


def generate_claim_code(db: sqlite3.Connection) -> str:
    """Generate a unique claim reference code like CLM-2026-0002."""
    year = datetime.utcnow().year
    row = db.execute("SELECT COALESCE(MAX(id), 0) + 1 AS next_num FROM claims").fetchone()
    seq = int(row["next_num"]) if row else 1
    while True:
        code = f"CLM-{year}-{seq:04d}"
        exists = db.execute("SELECT 1 FROM claims WHERE claim_code = ?", (code,)).fetchone()
        if not exists:
            return code
        seq += 1


def generate_pickup_code() -> str:
    """Generate a 6-character security desk verification handover code."""
    alphabet = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
    token = "".join(secrets.choice(alphabet) for _ in range(6))
    return f"PKP-{token}"


def submit_claim(
    db: sqlite3.Connection,
    item_id: int,
    claimant: Dict[str, Any],
    proof_description: str,
    identifying_detail: str = "",
    contact_phone: str = "",
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Submit a verification claim on an open or claim_pending item."""
    proof_description = (proof_description or "").strip()
    identifying_detail = (identifying_detail or "").strip()
    contact_phone = (contact_phone or claimant.get("phone") or "").strip()

    if len(proof_description) < 10:
        return None, "Please provide specific proof of ownership or discovery details (at least 10 characters)."

    item = db.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
    if not item:
        return None, "Target item not found."

    if item["user_id"] == claimant["id"]:
        return None, "You cannot submit a claim on your own reported item."

    if item["status"] in ("verified", "reclaimed", "closed"):
        return None, f"This item is already '{item['status']}' and is no longer accepting claims."

    dup = db.execute(
        """
        SELECT id FROM claims
        WHERE item_id = ? AND claimant_id = ? AND status IN ('pending', 'approved')
        """,
        (item_id, claimant["id"]),
    ).fetchone()
    if dup:
        return None, "You already have an active claim on this item."

    claim_code = generate_claim_code(db)
    cur = db.execute(
        """
        INSERT INTO claims (
            claim_code, item_id, claimant_id, proof_description,
            identifying_detail, contact_phone, status
        ) VALUES (?, ?, ?, ?, ?, ?, 'pending')
        """,
        (
            claim_code,
            item_id,
            claimant["id"],
            proof_description,
            identifying_detail,
            contact_phone,
        ),
    )
    claim_id = cur.lastrowid

    if item["status"] == "open":
        db.execute(
            "UPDATE items SET status = 'claim_pending', updated_at = datetime('now') WHERE id = ?",
            (item_id,),
        )
        db.execute(
            """
            INSERT INTO item_status_logs (item_id, changed_by, old_status, new_status, note)
            VALUES (?, ?, 'open', 'claim_pending', ?)
            """,
            (item_id, claimant["id"], f"Claim {claim_code} submitted by {claimant['full_name']}"),
        )

    db.execute(
        """
        INSERT INTO notifications (user_id, item_id, title, message)
        VALUES (?, ?, ?, ?)
        """,
        (
            item["user_id"],
            item_id,
            f"New Claim Received ({claim_code})",
            f"{claimant['full_name']} submitted an ownership/match verification claim on '{item['title']}'.",
        ),
    )
    db.commit()

    created = get_claim_by_id(db, claim_id)
    return created, None


def verify_claim(
    db: sqlite3.Connection,
    claim_id: int,
    reviewer: Dict[str, Any],
    action: str,
    reviewer_notes: str = "",
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """
    Process claim verification action ('approve', 'reject', 'complete').
    Authorized for the original item reporter or Staff/Campus Security Admin.
    """
    action = (action or "").strip().lower()
    if action not in ("approve", "reject", "complete"):
        return None, "Verification action must be 'approve', 'reject', or 'complete'."

    claim = db.execute(
        """
        SELECT c.*, i.user_id AS item_owner_id, i.title AS item_title,
               i.status AS item_status, i.reference_code AS item_reference_code
        FROM claims c
        JOIN items i ON i.id = c.item_id
        WHERE c.id = ?
        """,
        (claim_id,),
    ).fetchone()
    if not claim:
        return None, "Claim record not found."

    if claim["claimant_id"] == reviewer["id"] and not is_privileged(reviewer):
        return None, "You cannot verify your own claim."

    if claim["item_owner_id"] != reviewer["id"] and not is_privileged(reviewer):
        return None, "Only the item reporter or campus staff/security admin can verify claims."

    reviewer_notes = (reviewer_notes or "").strip()
    item_id = claim["item_id"]

    if action == "approve":
        if claim["status"] != "pending":
            return None, f"Only pending claims can be approved (current status: {claim['status']})."

        pickup_code = generate_pickup_code()
        db.execute(
            """
            UPDATE claims
            SET status = 'approved', verified_by = ?, reviewer_notes = ?,
                pickup_code = ?, verified_at = datetime('now')
            WHERE id = ?
            """,
            (reviewer["id"], reviewer_notes, pickup_code, claim_id),
        )
        # Reject competing pending claims on the same item
        db.execute(
            """
            UPDATE claims
            SET status = 'rejected', verified_by = ?,
                reviewer_notes = 'Another claim on this item was verified and approved.',
                verified_at = datetime('now')
            WHERE item_id = ? AND id != ? AND status = 'pending'
            """,
            (reviewer["id"], item_id, claim_id),
        )
        db.execute(
            "UPDATE items SET status = 'verified', updated_at = datetime('now') WHERE id = ?",
            (item_id,),
        )
        db.execute(
            """
            INSERT INTO item_status_logs (item_id, changed_by, old_status, new_status, note)
            VALUES (?, ?, ?, 'verified', ?)
            """,
            (
                item_id,
                reviewer["id"],
                claim["item_status"],
                f"Claim {claim['claim_code']} approved by {reviewer['full_name']}. Pickup code: {pickup_code}",
            ),
        )
        db.execute(
            """
            INSERT INTO notifications (user_id, item_id, title, message)
            VALUES (?, ?, ?, ?)
            """,
            (
                claim["claimant_id"],
                item_id,
                f"Claim Approved — Pickup Code {pickup_code}",
                f"Your claim ({claim['claim_code']}) for '{claim['item_title']}' was verified! Present pickup code {pickup_code} at the Security Desk.",
            ),
        )

    elif action == "reject":
        if claim["status"] != "pending":
            return None, f"Only pending claims can be rejected (current status: {claim['status']})."

        db.execute(
            """
            UPDATE claims
            SET status = 'rejected', verified_by = ?, reviewer_notes = ?,
                verified_at = datetime('now')
            WHERE id = ?
            """,
            (reviewer["id"], reviewer_notes or "Verification details did not match item record.", claim_id),
        )

        remaining_pending = db.execute(
            "SELECT COUNT(*) AS cnt FROM claims WHERE item_id = ? AND status = 'pending'",
            (item_id,),
        ).fetchone()["cnt"]
        if remaining_pending == 0 and claim["item_status"] == "claim_pending":
            db.execute(
                "UPDATE items SET status = 'open', updated_at = datetime('now') WHERE id = ?",
                (item_id,),
            )
            db.execute(
                """
                INSERT INTO item_status_logs (item_id, changed_by, old_status, new_status, note)
                VALUES (?, ?, 'claim_pending', 'open', ?)
                """,
                (item_id, reviewer["id"], f"Claim {claim['claim_code']} rejected; item reopened"),
            )

        db.execute(
            """
            INSERT INTO notifications (user_id, item_id, title, message)
            VALUES (?, ?, ?, ?)
            """,
            (
                claim["claimant_id"],
                item_id,
                f"Claim Update ({claim['claim_code']})",
                f"Your claim for '{claim['item_title']}' could not be verified: {reviewer_notes or 'Insufficient ownership proof.'}",
            ),
        )

    elif action == "complete":
        if claim["status"] != "approved":
            return None, "Only an approved claim can be marked as physically reclaimed/completed."

        db.execute(
            """
            UPDATE claims
            SET status = 'completed', verified_by = COALESCE(verified_by, ?),
                reviewer_notes = CASE WHEN ? != '' THEN ? ELSE reviewer_notes END,
                verified_at = COALESCE(verified_at, datetime('now'))
            WHERE id = ?
            """,
            (reviewer["id"], reviewer_notes, reviewer_notes, claim_id),
        )
        db.execute(
            "UPDATE items SET status = 'reclaimed', updated_at = datetime('now') WHERE id = ?",
            (item_id,),
        )
        db.execute(
            """
            INSERT INTO item_status_logs (item_id, changed_by, old_status, new_status, note)
            VALUES (?, ?, ?, 'reclaimed', ?)
            """,
            (
                item_id,
                reviewer["id"],
                claim["item_status"],
                f"Handover completed under {claim['claim_code']} ({claim['pickup_code'] or 'verified'})",
            ),
        )
        db.execute(
            """
            INSERT INTO notifications (user_id, item_id, title, message)
            VALUES (?, ?, ?, ?)
            """,
            (
                claim["claimant_id"],
                item_id,
                f"Item Reclaimed ({claim['item_reference_code']})",
                f"Handover completed for '{claim['item_title']}'. Status is now Reclaimed.",
            ),
        )

    db.commit()
    return get_claim_by_id(db, claim_id), None


def get_claim_by_id(db: sqlite3.Connection, claim_id: int) -> Optional[Dict[str, Any]]:
    row = db.execute(
        """
        SELECT c.*,
               i.reference_code AS item_reference_code, i.title AS item_title,
               i.report_type AS item_report_type, i.status AS item_status,
               i.user_id AS item_owner_id, i.secret_clue AS item_secret_clue,
               u.full_name AS claimant_name, u.email AS claimant_email,
               u.campus_id AS claimant_campus_id, u.role AS claimant_role,
               v.full_name AS verifier_name
        FROM claims c
        JOIN items i ON i.id = c.item_id
        JOIN users u ON u.id = c.claimant_id
        LEFT JOIN users v ON v.id = c.verified_by
        WHERE c.id = ?
        """,
        (claim_id,),
    ).fetchone()
    return dict(row) if row else None


def get_claims_for_item(db: sqlite3.Connection, item_id: int) -> List[Dict[str, Any]]:
    rows = db.execute(
        """
        SELECT c.*,
               u.full_name AS claimant_name, u.campus_id AS claimant_campus_id,
               u.role AS claimant_role, u.email AS claimant_email,
               v.full_name AS verifier_name
        FROM claims c
        JOIN users u ON u.id = c.claimant_id
        LEFT JOIN users v ON v.id = c.verified_by
        WHERE c.item_id = ?
        ORDER BY c.created_at DESC, c.id DESC
        """,
        (item_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def list_claims_for_user(db: sqlite3.Connection, user: Dict[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
    """Return submitted claims and claims awaiting review (all claims if staff/admin)."""
    submitted = db.execute(
        """
        SELECT c.*, i.reference_code AS item_reference_code, i.title AS item_title,
               i.report_type AS item_report_type, i.status AS item_status,
               l.name AS location_name
        FROM claims c
        JOIN items i ON i.id = c.item_id
        JOIN locations l ON l.id = i.location_id
        WHERE c.claimant_id = ?
        ORDER BY c.created_at DESC, c.id DESC
        """,
        (user["id"],),
    ).fetchall()

    if is_privileged(user):
        review_rows = db.execute(
            """
            SELECT c.*, i.reference_code AS item_reference_code, i.title AS item_title,
                   i.report_type AS item_report_type, i.status AS item_status,
                   i.secret_clue AS item_secret_clue, l.name AS location_name,
                   u.full_name AS claimant_name, u.campus_id AS claimant_campus_id,
                   u.email AS claimant_email, u.role AS claimant_role
            FROM claims c
            JOIN items i ON i.id = c.item_id
            JOIN locations l ON l.id = i.location_id
            JOIN users u ON u.id = c.claimant_id
            ORDER BY CASE c.status WHEN 'pending' THEN 0 WHEN 'approved' THEN 1 ELSE 2 END,
                     c.created_at DESC
            """
        ).fetchall()
    else:
        review_rows = db.execute(
            """
            SELECT c.*, i.reference_code AS item_reference_code, i.title AS item_title,
                   i.report_type AS item_report_type, i.status AS item_status,
                   i.secret_clue AS item_secret_clue, l.name AS location_name,
                   u.full_name AS claimant_name, u.campus_id AS claimant_campus_id,
                   u.email AS claimant_email, u.role AS claimant_role
            FROM claims c
            JOIN items i ON i.id = c.item_id
            JOIN locations l ON l.id = i.location_id
            JOIN users u ON u.id = c.claimant_id
            WHERE i.user_id = ?
            ORDER BY CASE c.status WHEN 'pending' THEN 0 WHEN 'approved' THEN 1 ELSE 2 END,
                     c.created_at DESC
            """,
            (user["id"],),
        ).fetchall()

    return {
        "submitted": [dict(r) for r in submitted],
        "to_review": [dict(r) for r in review_rows],
    }
