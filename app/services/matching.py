import re
import sqlite3
from datetime import date, datetime
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional, Set, Tuple

STOP_WORDS: Set[str] = {
    "a", "an", "and", "are", "as", "at", "be", "been", "by", "for", "from",
    "has", "have", "he", "her", "his", "i", "in", "is", "it", "its", "left",
    "lost", "found", "my", "near", "of", "on", "or", "our", "she", "some",
    "something", "that", "the", "their", "them", "there", "this", "to", "was",
    "were", "with", "within", "campus", "item", "report", "reported", "please",
}

RELATED_CATEGORIES: Dict[str, Set[str]] = {
    "electronics": {"bags-backpacks", "sports-lab-gear"},
    "id-documents": {"wallets-valuables", "books-stationery"},
    "wallets-valuables": {"id-documents", "bags-backpacks"},
    "bags-backpacks": {"electronics", "books-stationery", "wallets-valuables"},
    "books-stationery": {"bags-backpacks", "id-documents"},
    "keys-access": {"wallets-valuables", "bags-backpacks"},
    "bottles-apparel": {"bags-backpacks", "sports-lab-gear"},
    "sports-lab-gear": {"electronics", "bottles-apparel"},
}

NEARBY_ZONES: Dict[str, Set[str]] = {
    "Academic Zone": {"Library & Study", "Student Hub", "Campus Zone"},
    "Library & Study": {"Academic Zone", "Student Hub", "Campus Zone"},
    "Student Hub": {"Academic Zone", "Library & Study", "Sports & Outdoors", "Campus Zone"},
    "Sports & Outdoors": {"Student Hub", "Residential Zone", "Transit & Gate", "Campus Zone"},
    "Residential Zone": {"Sports & Outdoors", "Transit & Gate", "Campus Zone"},
    "Transit & Gate": {"Academic Zone", "Residential Zone", "Sports & Outdoors", "Campus Zone"},
    "Campus Zone": {"Academic Zone", "Library & Study", "Student Hub", "Transit & Gate"},
}


def normalize_token(token: str) -> str:
    """Lightweight normalization + singularization for campus item keywords."""
    t = token.lower().strip()
    if len(t) > 4 and t.endswith("ies"):
        return t[:-3] + "y"
    if len(t) > 4 and t.endswith("es") and not t.endswith(("ses", "xes", "zes")):
        return t[:-2]
    if len(t) > 3 and t.endswith("s") and not t.endswith("ss"):
        return t[:-1]
    return t


def tokenize(text: str) -> List[str]:
    """Extract normalized alphanumeric tokens excluding common stop words."""
    if not text:
        return []
    raw_tokens = re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", text.lower())
    cleaned: List[str] = []
    for tok in raw_tokens:
        if len(tok) < 2 or tok in STOP_WORDS:
            continue
        norm = normalize_token(tok)
        if norm and norm not in STOP_WORDS:
            cleaned.append(norm)
    return cleaned


def _parse_date(date_str: Optional[str]) -> Optional[date]:
    if not date_str:
        return None
    try:
        return datetime.strptime(date_str[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def compute_keyword_similarity(
    source_fields: Dict[str, str],
    candidate_fields: Dict[str, str],
) -> Tuple[float, List[str]]:
    """
    Compare weighted text fields (title, brand, color, description) using:
    1) Weighted token overlap (exact & singularized)
    2) Fuzzy token matching (SequenceMatcher >= 0.80) for minor spelling variations
    3) Title sequence similarity bonus
    Returns (score_0_to_1, matched_keywords_list).
    """
    src_title_toks = set(tokenize(source_fields.get("title", "")))
    src_brand_toks = set(tokenize(source_fields.get("brand_or_model", "")))
    src_color_toks = set(tokenize(source_fields.get("color", "")))
    src_desc_toks = set(tokenize(source_fields.get("description", "")))

    cand_title_toks = set(tokenize(candidate_fields.get("title", "")))
    cand_brand_toks = set(tokenize(candidate_fields.get("brand_or_model", "")))
    cand_color_toks = set(tokenize(candidate_fields.get("color", "")))
    cand_desc_toks = set(tokenize(candidate_fields.get("description", "")))

    src_weights: Dict[str, float] = {}
    for tok in src_desc_toks:
        src_weights[tok] = max(src_weights.get(tok, 0.0), 1.0)
    for tok in src_color_toks:
        src_weights[tok] = max(src_weights.get(tok, 0.0), 1.6)
    for tok in src_brand_toks:
        src_weights[tok] = max(src_weights.get(tok, 0.0), 2.0)
    for tok in src_title_toks:
        src_weights[tok] = max(src_weights.get(tok, 0.0), 2.4)

    cand_all = cand_title_toks | cand_brand_toks | cand_color_toks | cand_desc_toks
    src_all = set(src_weights.keys())

    if not src_all or not cand_all:
        return 0.0, []

    total_weight = sum(src_weights.values())
    matched_weight = 0.0
    matched_keywords: List[str] = []

    for s_tok, weight in src_weights.items():
        if s_tok in cand_all:
            field_boost = 1.15 if (s_tok in cand_title_toks or s_tok in cand_brand_toks) else 1.0
            matched_weight += weight * field_boost
            matched_keywords.append(s_tok)
            continue

        best_fuzzy = 0.0
        for c_tok in cand_all:
            if len(s_tok) >= 4 and len(c_tok) >= 4 and (s_tok in c_tok or c_tok in s_tok):
                best_fuzzy = max(best_fuzzy, 0.85)
            else:
                ratio = SequenceMatcher(None, s_tok, c_tok).ratio()
                if ratio >= 0.80:
                    best_fuzzy = max(best_fuzzy, ratio)
        if best_fuzzy > 0:
            matched_weight += weight * best_fuzzy * 0.85
            matched_keywords.append(s_tok)

    weighted_recall = min(1.0, matched_weight / max(total_weight, 1e-6))
    jaccard = len(src_all & cand_all) / max(len(src_all | cand_all), 1)
    title_seq = SequenceMatcher(
        None,
        " ".join(sorted(src_title_toks)),
        " ".join(sorted(cand_title_toks)),
    ).ratio()

    combined = (0.65 * weighted_recall) + (0.20 * jaccard) + (0.15 * title_seq)
    return min(1.0, combined), sorted(set(matched_keywords))[:6]


def score_candidate_pair(
    source_item: Dict[str, Any],
    candidate_item: Dict[str, Any],
    days_window: int = 30,
) -> Dict[str, Any]:
    """
    Score a lost<->found candidate pair across 4 weighted criteria:
      - Keyword & attribute match: 45 points
      - Category match:           25 points
      - Location proximity:       15 points
      - Date proximity:           15 points
    """
    reasons: List[str] = []

    kw_ratio, matched_keywords = compute_keyword_similarity(source_item, candidate_item)
    kw_points = kw_ratio * 45.0
    if matched_keywords:
        reasons.append(f"Matched keywords: {', '.join(matched_keywords)}")

    src_cat_id = source_item.get("category_id")
    cand_cat_id = candidate_item.get("category_id")
    src_cat_slug = source_item.get("category_slug", "")
    cand_cat_slug = candidate_item.get("category_slug", "")

    if src_cat_id == cand_cat_id:
        cat_points = 25.0
        reasons.append(f"Same category: {candidate_item.get('category_name', '')}")
    elif cand_cat_slug in RELATED_CATEGORIES.get(src_cat_slug, set()):
        cat_points = 10.0
        reasons.append(f"Related category: {candidate_item.get('category_name', '')}")
    else:
        cat_points = 0.0

    src_loc_id = source_item.get("location_id")
    cand_loc_id = candidate_item.get("location_id")
    src_zone = source_item.get("location_zone", "")
    cand_zone = candidate_item.get("location_zone", "")

    if src_loc_id == cand_loc_id:
        loc_points = 15.0
        reasons.append(f"Same campus location: {candidate_item.get('location_name', '')}")
    elif src_zone and src_zone == cand_zone:
        loc_points = 9.0
        reasons.append(f"Same campus zone: {cand_zone}")
    elif cand_zone in NEARBY_ZONES.get(src_zone, set()):
        loc_points = 4.0
        reasons.append(f"Adjacent zone: {cand_zone}")
    else:
        loc_points = 0.0

    src_date = _parse_date(source_item.get("incident_date"))
    cand_date = _parse_date(candidate_item.get("incident_date"))
    date_points = 5.0
    if src_date and cand_date:
        diff_days = abs((cand_date - src_date).days)
        window = max(days_window, 1)
        if diff_days <= window:
            date_points = 15.0 * max(0.0, 1.0 - (diff_days / (window + 1)))
        else:
            date_points = 0.0

        if source_item.get("report_type") == "lost" and cand_date >= src_date and diff_days <= 7:
            date_points = min(15.0, date_points + 1.5)
        elif source_item.get("report_type") == "found" and cand_date <= src_date and diff_days <= 7:
            date_points = min(15.0, date_points + 1.5)

        if diff_days == 0:
            reasons.append("Reported on the same day")
        elif diff_days == 1:
            reasons.append("Reported 1 day apart")
        elif diff_days <= 7:
            reasons.append(f"Reported {diff_days} days apart")

    total_score = round(min(100.0, kw_points + cat_points + loc_points + date_points), 1)

    if total_score >= 70:
        level = "High Match"
    elif total_score >= 45:
        level = "Good Match"
    else:
        level = "Possible Match"

    return {
        "match_score": total_score,
        "match_level": level,
        "matched_keywords": matched_keywords,
        "score_breakdown": {
            "keyword_score": round(kw_points, 1),
            "category_score": round(cat_points, 1),
            "location_score": round(loc_points, 1),
            "date_score": round(date_points, 1),
        },
        "match_reasons": reasons,
    }


def _fetch_item_with_joins(db: sqlite3.Connection, item_id: int) -> Optional[Dict[str, Any]]:
    row = db.execute(
        """
        SELECT i.*,
               c.name AS category_name, c.slug AS category_slug, c.icon AS category_icon,
               l.name AS location_name, l.zone AS location_zone, l.building_code AS location_code,
               ca.name AS institution_name, ca.short_code AS institution_code,
               u.full_name AS reporter_name, u.role AS reporter_role
        FROM items i
        JOIN categories c ON c.id = i.category_id
        JOIN locations l ON l.id = i.location_id
        JOIN campuses ca ON ca.id = i.institution_id
        JOIN users u ON u.id = i.user_id
        WHERE i.id = ?
        """,
        (item_id,),
    ).fetchone()
    return dict(row) if row else None


def find_smart_matches(
    db: sqlite3.Connection,
    item_id: int,
    category_id: Optional[int] = None,
    location_id: Optional[int] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    days_window: int = 30,
    min_score: float = 20.0,
    limit: int = 8,
    exclude_same_user: bool = False,
    same_campus_only: bool = True,
) -> List[Dict[str, Any]]:
    """
    Query opposite-type items from SQLite scoped to the item's campus and filtered by
    optional category, date range, and location, ranking closest matches at the top.
    """
    source = _fetch_item_with_joins(db, item_id)
    if not source:
        return []

    target_type = "found" if source["report_type"] == "lost" else "lost"

    sql = """
        SELECT i.id, i.reference_code, i.user_id, i.institution_id, i.report_type,
               i.title, i.description, i.category_id, i.location_id, i.location_detail,
               i.incident_date, i.color, i.brand_or_model, i.image_path, i.status, i.created_at,
               c.name AS category_name, c.slug AS category_slug, c.icon AS category_icon,
               l.name AS location_name, l.zone AS location_zone, l.building_code AS location_code,
               ca.name AS institution_name, ca.short_code AS institution_code,
               u.full_name AS reporter_name, u.role AS reporter_role
        FROM items i
        JOIN categories c ON c.id = i.category_id
        JOIN locations l ON l.id = i.location_id
        JOIN campuses ca ON ca.id = i.institution_id
        JOIN users u ON u.id = i.user_id
        WHERE i.report_type = ?
          AND i.id != ?
          AND i.status IN ('open', 'claim_pending')
    """
    params: List[Any] = [target_type, item_id]

    if same_campus_only and source.get("institution_id"):
        sql += " AND i.institution_id = ?"
        params.append(source["institution_id"])

    if exclude_same_user:
        sql += " AND i.user_id != ?"
        params.append(source["user_id"])

    if category_id:
        sql += " AND i.category_id = ?"
        params.append(category_id)

    if location_id:
        sql += " AND i.location_id = ?"
        params.append(location_id)

    src_date = _parse_date(source.get("incident_date"))
    effective_from = date_from
    effective_to = date_to
    if not effective_from and not effective_to and src_date and days_window > 0:
        effective_from = date.fromordinal(src_date.toordinal() - days_window).isoformat()
        effective_to = date.fromordinal(src_date.toordinal() + days_window).isoformat()

    if effective_from:
        sql += " AND i.incident_date >= ?"
        params.append(effective_from)
    if effective_to:
        sql += " AND i.incident_date <= ?"
        params.append(effective_to)

    candidates = db.execute(sql, params).fetchall()

    ranked: List[Dict[str, Any]] = []
    for row in candidates:
        cand = dict(row)
        scoring = score_candidate_pair(source, cand, days_window=days_window)
        if scoring["match_score"] >= min_score:
            cand.update(scoring)
            ranked.append(cand)

    ranked.sort(
        key=lambda x: (
            x["match_score"],
            x["score_breakdown"]["keyword_score"],
            x["score_breakdown"]["category_score"],
            x["created_at"],
        ),
        reverse=True,
    )
    return ranked[:limit]


def rank_search_results(
    rows: List[sqlite3.Row],
    query: str,
    target_category_id: Optional[int] = None,
    target_location_id: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """
    Rank SQLite search rows so closest keyword matches appear at the top,
    while preserving contextual boosts for category and location filters.
    """
    q_clean = (query or "").strip()
    if not q_clean:
        return [dict(r) for r in rows]

    q_tokens = tokenize(q_clean)
    q_lower = q_clean.lower()

    query_profile = {
        "title": q_clean,
        "brand_or_model": q_clean,
        "color": q_clean,
        "description": q_clean,
    }

    scored: List[Dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        kw_ratio, matched_kw = compute_keyword_similarity(query_profile, item)

        title_lower = (item.get("title") or "").lower()
        desc_lower = (item.get("description") or "").lower()
        brand_lower = (item.get("brand_or_model") or "").lower()
        ref_lower = (item.get("reference_code") or "").lower()

        exact_bonus = 0.0
        if q_lower in title_lower or q_lower == ref_lower:
            exact_bonus += 0.35
        elif q_lower in brand_lower:
            exact_bonus += 0.25
        elif q_lower in desc_lower:
            exact_bonus += 0.15

        item_tokens = set(
            tokenize(
                f"{item.get('title', '')} {item.get('brand_or_model', '')} "
                f"{item.get('color', '')} {item.get('description', '')}"
            )
        )
        all_tokens_hit = bool(q_tokens) and all(
            any(qt == it or qt in it for it in item_tokens) for qt in q_tokens
        )
        if all_tokens_hit:
            exact_bonus += 0.20

        context_bonus = 0.0
        if target_category_id and item.get("category_id") == target_category_id:
            context_bonus += 0.08
        if target_location_id and item.get("location_id") == target_location_id:
            context_bonus += 0.06

        relevance = round(min(100.0, (kw_ratio * 65.0) + (exact_bonus * 100.0 * 0.30) + (context_bonus * 100.0)), 1)

        if relevance > 0 or ref_lower == q_lower:
            item["relevance_score"] = relevance
            item["matched_keywords"] = matched_kw
            scored.append(item)

    scored.sort(
        key=lambda x: (x.get("relevance_score", 0.0), x.get("created_at", "")),
        reverse=True,
    )
    return scored
