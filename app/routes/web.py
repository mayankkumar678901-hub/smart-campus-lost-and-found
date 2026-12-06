from datetime import date

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)

from app.auth import (
    authenticate_user,
    get_current_user,
    is_privileged,
    login_required,
    register_user,
    staff_or_admin_required,
    validate_csrf_token,
)
from app.db import get_db
from app.services.campus_service import (
    assign_user_campus,
    create_campus,
    get_campus_detail,
    list_campuses,
    resolve_active_campus,
)
from app.services.claims_service import (
    get_claims_for_item,
    list_claims_for_user,
    submit_claim,
    verify_claim,
)
from app.services.items_service import (
    create_item,
    get_item_detail,
    get_portal_stats,
    search_items,
    update_item_status,
)
from app.services.matching import find_smart_matches

web_bp = Blueprint("web", __name__)


def _parse_int(value):
    if value in (None, "", "all"):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _require_valid_csrf():
    if not validate_csrf_token():
        abort(400, description="Invalid or expired security token. Please refresh and try again.")


def _get_active_campus(db):
    user = get_current_user()
    return resolve_active_campus(
        db,
        user=user,
        session_campus_id=session.get("active_campus_id"),
    )


@web_bp.route("/")
def index():
    """Campus Lost & Found landing portal scoped to the active campus."""
    db = get_db()
    active_campus = _get_active_campus(db)
    campus_id = active_campus["id"] if active_campus else None

    stats = get_portal_stats(db, institution_id=campus_id)
    categories = db.execute("SELECT * FROM categories ORDER BY id").fetchall()
    locations = (
        active_campus["locations"]
        if active_campus
        else db.execute("SELECT * FROM locations ORDER BY id").fetchall()
    )

    recent_lost, _ = search_items(db, report_type="lost", institution_id=campus_id, limit=4)
    recent_found, _ = search_items(db, report_type="found", institution_id=campus_id, limit=4)

    return render_template(
        "index.html",
        stats=stats,
        categories=categories,
        locations=locations,
        recent_lost=recent_lost,
        recent_found=recent_found,
    )


@web_bp.route("/campuses", methods=["GET", "POST"])
def campuses():
    """Browse existing campuses or register a brand-new campus with its details & locations."""
    db = get_db()
    if request.method == "POST":
        _require_valid_csrf()
        campus, error = create_campus(db, request.form.to_dict())
        if error:
            flash(error, "danger")
            return render_template(
                "campuses.html",
                campuses=list_campuses(db),
                form=request.form,
            ), 400

        session["active_campus_id"] = campus["id"]
        user = get_current_user()
        if user:
            assign_user_campus(db, user["id"], campus["id"])
        flash(
            f"Campus '{campus['name']}' ({campus['short_code']}) is ready! Showing your campus details and locations.",
            "success",
        )
        return redirect(url_for("web.index"))

    q = request.args.get("q", "").strip()
    return render_template(
        "campuses.html",
        campuses=list_campuses(db, query=q),
        search_q=q,
        form={},
    )


@web_bp.route("/campuses/select", methods=["POST"])
def select_campus():
    """Switch the active campus across the portal (and optionally update user's profile campus)."""
    _require_valid_csrf()
    db = get_db()
    campus_id = _parse_int(request.form.get("institution_id"))
    if not campus_id:
        flash("Please choose a valid campus.", "warning")
        return redirect(request.form.get("next") or url_for("web.index"))

    campus = get_campus_detail(db, campus_id)
    if not campus:
        flash("Selected campus not found.", "danger")
        return redirect(url_for("web.index"))

    session["active_campus_id"] = campus["id"]
    user = get_current_user()
    if user and request.form.get("assign_profile") == "1":
        assign_user_campus(db, user["id"], campus["id"])
        flash(f"Your profile and portal switched to {campus['name']} ({campus['short_code']}).", "success")
    else:
        flash(f"Now viewing {campus['name']} ({campus['short_code']}) portal.", "info")

    next_target = request.form.get("next") or url_for("web.index")
    return redirect(next_target)


@web_bp.route("/login", methods=["GET", "POST"])
def login():
    """Sign in via Campus Email/ID or 1-click Demo Role login."""
    if get_current_user():
        return redirect(url_for("web.dashboard"))

    if request.method == "POST":
        _require_valid_csrf()
        identifier = request.form.get("identifier", "")
        password = request.form.get("password", "")
        user = authenticate_user(identifier, password)
        if not user:
            flash("Invalid campus email / ID or password.", "danger")
            return render_template("login.html"), 401

        session.clear()
        session["user_id"] = user["id"]
        if user.get("institution_id"):
            session["active_campus_id"] = user["institution_id"]
        session.permanent = True
        flash(
            f"Welcome back, {user['full_name']}! Loaded {user.get('institution_name') or 'your campus'} portal.",
            "success",
        )
        next_url = request.args.get("next") or url_for("web.dashboard")
        return redirect(next_url)

    return render_template("login.html")


@web_bp.route("/register", methods=["GET", "POST"])
def register():
    """Create a Student or Staff account, selecting an existing campus or adding a new one inline."""
    if get_current_user():
        return redirect(url_for("web.dashboard"))

    db = get_db()
    campuses_list = [get_campus_detail(db, c["id"]) for c in list_campuses(db)]

    if request.method == "POST":
        _require_valid_csrf()
        campus_mode = request.form.get("campus_mode", "existing")
        institution_id = _parse_int(request.form.get("institution_id"))

        if campus_mode == "new":
            campus_obj, campus_err = create_campus(
                db,
                {
                    "name": request.form.get("new_campus_name", ""),
                    "short_code": request.form.get("new_campus_code", ""),
                    "city": request.form.get("new_campus_city", ""),
                    "state": request.form.get("new_campus_state", ""),
                    "security_desk_location": request.form.get("new_campus_desk", ""),
                    "helpdesk_email": request.form.get("new_campus_email", ""),
                    "helpdesk_phone": request.form.get("new_campus_phone", ""),
                    "custom_locations": request.form.get("new_campus_locations", ""),
                },
            )
            if campus_err:
                flash(campus_err, "danger")
                return render_template("register.html", form=request.form, campuses_full=campuses_list), 400
            institution_id = campus_obj["id"]

        user, error = register_user(
            full_name=request.form.get("full_name", ""),
            email=request.form.get("email", ""),
            campus_id=request.form.get("campus_id", ""),
            password=request.form.get("password", ""),
            role=request.form.get("role", "student"),
            department=request.form.get("department", ""),
            phone=request.form.get("phone", ""),
            institution_id=institution_id,
        )
        if error:
            flash(error, "danger")
            return render_template("register.html", form=request.form, campuses_full=campuses_list), 400

        session.clear()
        session["user_id"] = user["id"]
        if user.get("institution_id"):
            session["active_campus_id"] = user["institution_id"]
        session.permanent = True
        flash(
            f"Account created! Loaded {user.get('institution_name') or 'your campus'} details and dashboard.",
            "success",
        )
        return redirect(url_for("web.dashboard"))

    return render_template("register.html", form={}, campuses_full=campuses_list)


@web_bp.route("/logout", methods=["POST"])
def logout():
    """Sign out of the current session."""
    _require_valid_csrf()
    session.clear()
    flash("You have been signed out.", "info")
    return redirect(url_for("web.index"))


@web_bp.route("/search")
def search():
    """Search & filter lost/found items by campus, keyword, category, date range, and location."""
    db = get_db()
    active_campus = _get_active_campus(db)
    categories = db.execute("SELECT * FROM categories ORDER BY id").fetchall()

    raw_inst = request.args.get("institution_id")
    if raw_inst == "all":
        filter_campus_id = None
    elif raw_inst:
        filter_campus_id = _parse_int(raw_inst)
    else:
        filter_campus_id = active_campus["id"] if active_campus else None

    if filter_campus_id:
        locations = db.execute(
            "SELECT * FROM locations WHERE campus_id = ? ORDER BY id",
            (filter_campus_id,),
        ).fetchall()
    else:
        locations = db.execute(
            """
            SELECT l.*, c.short_code AS campus_code
            FROM locations l
            JOIN campuses c ON c.id = l.campus_id
            ORDER BY c.short_code, l.id
            """
        ).fetchall()

    q = request.args.get("q", "").strip()
    report_type = request.args.get("type", "").strip().lower()
    category_id = _parse_int(request.args.get("category_id"))
    location_id = _parse_int(request.args.get("location_id"))
    date_from = request.args.get("date_from", "").strip()
    date_to = request.args.get("date_to", "").strip()
    status = request.args.get("status", "").strip().lower()
    sort = request.args.get("sort", "smart").strip().lower()

    items, total = search_items(
        db,
        query=q,
        report_type=report_type or None,
        category_id=category_id,
        location_id=location_id,
        institution_id=filter_campus_id,
        date_from=date_from or None,
        date_to=date_to or None,
        status=status or None,
        sort=sort,
        limit=60,
    )

    return render_template(
        "search.html",
        items=items,
        total=total,
        categories=categories,
        locations=locations,
        filters={
            "q": q,
            "type": report_type,
            "category_id": category_id,
            "location_id": location_id,
            "institution_id": "all" if raw_inst == "all" else filter_campus_id,
            "date_from": date_from,
            "date_to": date_to,
            "status": status,
            "sort": sort,
        },
    )


@web_bp.route("/report", methods=["GET", "POST"])
@login_required
def report_item():
    """Log a new Lost or Found item within the active campus and run the smart matcher."""
    db = get_db()
    active_campus = _get_active_campus(db)
    categories = db.execute("SELECT * FROM categories ORDER BY id").fetchall()
    locations = (
        active_campus["locations"]
        if active_campus
        else db.execute("SELECT * FROM locations ORDER BY id").fetchall()
    )
    default_type = request.args.get("type", "lost").lower()
    if default_type not in ("lost", "found"):
        default_type = "lost"

    if request.method == "POST":
        _require_valid_csrf()
        user = get_current_user()
        form_data = request.form.to_dict()
        if active_campus and not form_data.get("institution_id"):
            form_data["institution_id"] = active_campus["id"]
        image_file = request.files.get("image")

        item, matches, error = create_item(db, user["id"], form_data, image_file=image_file)
        if error:
            flash(error, "danger")
            return render_template(
                "report.html",
                categories=categories,
                locations=locations,
                default_type=form_data.get("report_type", default_type),
                today=date.today().isoformat(),
                form=form_data,
            ), 400

        if matches:
            flash(
                f"Report {item['reference_code']} logged! Smart Matcher found {len(matches)} potential match(es) at {item['institution_code']}.",
                "success",
            )
        else:
            flash(
                f"Report {item['reference_code']} logged for {item['institution_name']}!",
                "success",
            )
        return redirect(url_for("web.item_detail", item_id=item["id"]))

    return render_template(
        "report.html",
        categories=categories,
        locations=locations,
        default_type=default_type,
        today=date.today().isoformat(),
        form={},
    )


@web_bp.route("/items/<int:item_id>")
def item_detail(item_id: int):
    """Show item details, campus info, status audit timeline, smart matches, and claims."""
    db = get_db()
    viewer = get_current_user()
    item = get_item_detail(db, item_id, viewer=viewer)
    if not item:
        abort(404)

    days_window = _parse_int(request.args.get("days_window")) or 30
    filter_cat = _parse_int(request.args.get("match_category_id"))
    filter_loc = _parse_int(request.args.get("match_location_id"))

    smart_matches = find_smart_matches(
        db,
        item_id=item_id,
        category_id=filter_cat,
        location_id=filter_loc,
        days_window=max(1, days_window),
        min_score=20.0,
        limit=6,
    )

    can_manage = bool(viewer and (viewer["id"] == item["user_id"] or is_privileged(viewer)))
    claims = get_claims_for_item(db, item_id) if viewer else []

    visible_claims = []
    for cl in claims:
        if can_manage or (viewer and cl["claimant_id"] == viewer["id"]):
            visible_claims.append(cl)

    categories = db.execute("SELECT * FROM categories ORDER BY id").fetchall()
    locations = db.execute(
        "SELECT * FROM locations WHERE campus_id = ? ORDER BY id",
        (item["institution_id"],),
    ).fetchall()

    return render_template(
        "item_detail.html",
        item=item,
        smart_matches=smart_matches,
        claims=visible_claims,
        can_manage=can_manage,
        categories=categories,
        locations=locations,
        match_filters={
            "days_window": days_window,
            "match_category_id": filter_cat,
            "match_location_id": filter_loc,
        },
    )


@web_bp.route("/items/<int:item_id>/claim", methods=["POST"])
@login_required
def submit_item_claim(item_id: int):
    """Handle ownership/discovery claim submission on an item."""
    _require_valid_csrf()
    user = get_current_user()
    claim, error = submit_claim(
        get_db(),
        item_id=item_id,
        claimant=user,
        proof_description=request.form.get("proof_description", ""),
        identifying_detail=request.form.get("identifying_detail", ""),
        contact_phone=request.form.get("contact_phone", ""),
    )
    if error:
        flash(error, "danger")
    else:
        flash(
            f"Verification claim {claim['claim_code']} submitted! You'll be notified once reviewed.",
            "success",
        )
    return redirect(url_for("web.item_detail", item_id=item_id))


@web_bp.route("/items/<int:item_id>/status", methods=["POST"])
@login_required
def change_item_status(item_id: int):
    """Handle item status lifecycle transitions."""
    _require_valid_csrf()
    user = get_current_user()
    _, error = update_item_status(
        get_db(),
        item_id=item_id,
        actor=user,
        new_status=request.form.get("status", ""),
        note=request.form.get("note", ""),
    )
    if error:
        flash(error, "danger")
    else:
        flash("Item status updated and logged in timeline.", "success")
    return redirect(url_for("web.item_detail", item_id=item_id))


@web_bp.route("/claims/<int:claim_id>/verify", methods=["POST"])
@login_required
def verify_item_claim(claim_id: int):
    """Approve, reject, or complete physical pickup for a claim."""
    _require_valid_csrf()
    user = get_current_user()
    claim, error = verify_claim(
        get_db(),
        claim_id=claim_id,
        reviewer=user,
        action=request.form.get("action", ""),
        reviewer_notes=request.form.get("reviewer_notes", ""),
    )
    if error:
        flash(error, "danger")
        next_target = request.form.get("next") or url_for("web.dashboard")
        return redirect(next_target)

    action = request.form.get("action", "").lower()
    if action == "approve":
        flash(
            f"Claim {claim['claim_code']} approved! Pickup code generated: {claim['pickup_code']}",
            "success",
        )
    elif action == "complete":
        flash(f"Handover completed! Item {claim['item_reference_code']} marked Reclaimed.", "success")
    else:
        flash(f"Claim {claim['claim_code']} rejected.", "info")

    next_target = request.form.get("next") or url_for("web.item_detail", item_id=claim["item_id"])
    return redirect(next_target)


@web_bp.route("/dashboard")
@login_required
def dashboard():
    """User personal workspace showing campus profile, reported items, claims, and alerts."""
    db = get_db()
    user = get_current_user()
    user_campus = (
        get_campus_detail(db, user["institution_id"])
        if user.get("institution_id")
        else _get_active_campus(db)
    )
    campus_stats = get_portal_stats(db, institution_id=user_campus["id"] if user_campus else None)

    my_items = [
        dict(r)
        for r in db.execute(
            """
            SELECT i.*, c.name AS category_name, c.icon AS category_icon,
                   l.name AS location_name, ca.short_code AS institution_code
            FROM items i
            JOIN categories c ON c.id = i.category_id
            JOIN locations l ON l.id = i.location_id
            JOIN campuses ca ON ca.id = i.institution_id
            WHERE i.user_id = ?
            ORDER BY i.created_at DESC
            """,
            (user["id"],),
        ).fetchall()
    ]

    for item in my_items:
        item["match_count"] = len(
            find_smart_matches(db, item["id"], min_score=45.0, limit=3)
        )

    claims_data = list_claims_for_user(db, user)
    notifications = [
        dict(r)
        for r in db.execute(
            """
            SELECT n.*, i.reference_code
            FROM notifications n
            LEFT JOIN items i ON i.id = n.item_id
            WHERE n.user_id = ?
            ORDER BY n.is_read ASC, n.created_at DESC
            LIMIT 15
            """,
            (user["id"],),
        ).fetchall()
    ]

    return render_template(
        "dashboard.html",
        user_campus=user_campus,
        campus_stats=campus_stats,
        my_items=my_items,
        submitted_claims=claims_data["submitted"],
        incoming_claims=claims_data["to_review"],
        notifications=notifications,
    )


@web_bp.route("/desk")
@staff_or_admin_required
def verification_desk():
    """Staff and Campus Security Admin Verification & Moderation Desk."""
    db = get_db()
    user = get_current_user()
    active_campus = _get_active_campus(db)
    campus_id = active_campus["id"] if active_campus else None
    stats = get_portal_stats(db, institution_id=campus_id)
    claims_data = list_claims_for_user(db, user)
    recent_items, _ = search_items(db, institution_id=campus_id, limit=25)

    return render_template(
        "desk.html",
        stats=stats,
        claims=claims_data["to_review"],
        recent_items=recent_items,
    )


@web_bp.route("/notifications/read", methods=["POST"])
@login_required
def read_notifications():
    """Mark all user notifications as read."""
    _require_valid_csrf()
    user = get_current_user()
    db = get_db()
    db.execute("UPDATE notifications SET is_read = 1 WHERE user_id = ?", (user["id"],))
    db.commit()
    flash("All notifications marked as read.", "info")
    return redirect(url_for("web.dashboard"))


@web_bp.route("/uploads/<path:filename>")
def uploaded_file(filename: str):
    """Serve safely uploaded item photos."""
    return send_from_directory(current_app.config["UPLOAD_FOLDER"], filename)


@web_bp.route("/api-docs")
def api_docs():
    """Built-in REST API & Smart Matching Algorithm documentation page."""
    return render_template("api_docs.html")
