
import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from flask import (
    Flask, request, jsonify, send_from_directory,
    session, redirect
)
from datetime import timedelta
from werkzeug.security import check_password_hash
from flask_limiter import Limiter

ROOT = Path(__file__).resolve().parent.parent
app = Flask(__name__, static_folder=None)

app.config.update(
    SECRET_KEY=os.environ["SECRET_KEY"],
    SESSION_COOKIE_NAME="dategen_session",
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SECURE=True,
    SESSION_COOKIE_SAMESITE="Strict",
    PERMANENT_SESSION_LIFETIME=timedelta(days=30),
    SESSION_REFRESH_EACH_REQUEST=False,
    MAX_CONTENT_LENGTH=16 * 1024
)

PASSWORD_HASH = os.environ["APP_PASSWORD_HASH"]

limiter = Limiter(
    key_func=lambda: "login",
    app=app,
    storage_uri="memory://"
)

CATEGORIES = {"restaurants", "activities", "desserts"}

FIELDS = ("category", "name", "location", "budget", "duration", "setting")

OPTIONS = {
    "location": {"", "cincinnati", "columbus", "both"},
    "budget": {"", "$", "$$", "$$$"},
    "duration": {"", "under-1hr", "1-2hrs", "2plus-hrs"},
    "setting": {"", "indoor", "outdoor", "both"}
}

@app.before_request
def require_authentication():
    public_endpoints = {
        "login_page",
        "login",
        "css",
        "assets",
        "health"
    }

    # Require JSON for API write operations.
    if request.path.startswith("/api/"):
        if request.method in {"POST", "PATCH", "DELETE"}:
            if not request.is_json:
                return jsonify(error="JSON required"), 415

    if request.endpoint in public_endpoints:
        return

    if session.get("authenticated") is True:
        return

    if request.path.startswith("/api/"):
        return jsonify(error="Unauthorized"), 401

    return redirect("/login")


@app.get("/login")
def login_page():
    if session.get("authenticated") is True:
        return redirect("/")

    return send_from_directory(ROOT, "login.html")


@app.post("/api/login")
@limiter.limit("5 per minute; 30 per hour")
def login():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify(error="Invalid request"), 400

    password = data.get("password", "")

    if not isinstance(password, str) or len(password) > 256:
        return jsonify(error="Invalid password"), 400

    if not check_password_hash(PASSWORD_HASH, password):
        return jsonify(error="Incorrect password"), 401

    session.clear()
    session.permanent = True
    session["authenticated"] = True

    return jsonify(success=True)


@app.post("/api/logout")
def logout():
    session.clear()
    return jsonify(success=True)


@app.errorhandler(429)
def rate_limit_error(error):
    return jsonify(
        error="Too many login attempts. Try again later."
    ), 429


# Database connection
def get_db():
    return psycopg.connect(
        host=os.environ.get("DB_HOST", "db"),
        port=5432,
        dbname=os.environ.get("DB_NAME", "date_generator"),
        user=os.environ.get("DB_USER", "date_app"),
        password=os.environ["DB_PASSWORD"],
        row_factory=dict_row,
        connect_timeout=5
    )


# Input validation
def validate_idea(data, partial=False):
    if not isinstance(data, dict):
        raise ValueError("Invalid request body")

    if not data or set(data) - set(FIELDS):
        raise ValueError("Invalid fields")

    cleaned = {}

    for field in FIELDS:
        if field not in data:
            if partial:
                continue
            if field in ("category", "name"):
                raise ValueError(f"{field} is required")

        value = data.get(field, "")

        if not isinstance(value, str):
            raise ValueError(f"Invalid {field}")

        value = value.strip()

        if field == "category" and value not in CATEGORIES:
            raise ValueError("Invalid category")

        if field == "name" and not 1 <= len(value) <= 200:
            raise ValueError("Name must be 1-200 characters")

        if field in OPTIONS and value not in OPTIONS[field]:
            raise ValueError(f"Invalid {field}")

        cleaned[field] = value

    return cleaned


# Retrieve all ideas
@app.get("/api/ideas")
def get_ideas():
    with get_db() as conn:
        rows = conn.execute("""
            SELECT * FROM date_ideas
            ORDER BY category, name
        """).fetchall()

    return jsonify(rows)


# Add an idea
@app.post("/api/ideas")
def add_idea():
    data = validate_idea(request.get_json(silent=True))

    with get_db() as conn:
        row = conn.execute("""
            INSERT INTO date_ideas
                (category, name, location, budget, duration, setting)
            VALUES
                (%(category)s, %(name)s, %(location)s,
                 %(budget)s, %(duration)s, %(setting)s)
            RETURNING *
        """, data).fetchone()

    return jsonify(row), 201


# Edit an idea
@app.patch("/api/ideas/<uuid:idea_id>")
def update_idea(idea_id):
    data = validate_idea(
        request.get_json(silent=True), partial=True
    )

    # Field names have already been validated.
    assignments = ", ".join(
        f"{field} = %s" for field in data
    )

    with get_db() as conn:
        row = conn.execute(
            f"""
            UPDATE date_ideas
            SET {assignments}
            WHERE id = %s
            RETURNING *
            """,
            [*data.values(), idea_id]
        ).fetchone()

    if row is None:
        return jsonify(error="Idea not found"), 404

    return jsonify(row)


# Remove an idea
@app.delete("/api/ideas/<uuid:idea_id>")
def delete_idea(idea_id):
    with get_db() as conn:
        row = conn.execute("""
            DELETE FROM date_ideas
            WHERE id = %s
            RETURNING id
        """, (idea_id,)).fetchone()

    if row is None:
        return jsonify(error="Idea not found"), 404

    return "", 204


# Health check
@app.get("/api/health")
def health():
    try:
        with get_db() as conn:
            conn.execute("SELECT 1")

        return jsonify(status="healthy", database="connected")

    except psycopg.Error:
        return jsonify(status="unhealthy"), 503


# Frontend routes
@app.get("/")
@app.get("/index.html")
def index():
    return send_from_directory(ROOT, "index.html")


@app.get("/css/<path:filename>")
def css(filename):
    return send_from_directory(ROOT / "css", filename)


@app.get("/js/<path:filename>")
def javascript(filename):
    return send_from_directory(ROOT / "js", filename)


@app.get("/manifest.json")
@app.get("/favicon.svg")
@app.get("/favicon.ico")
def assets():
    return send_from_directory(ROOT, request.path.lstrip("/"))


# Error handling
@app.errorhandler(ValueError)
def validation_error(error):
    return jsonify(error=str(error)), 400


@app.errorhandler(psycopg.Error)
def database_error(error):
    app.logger.error("Database operation failed")
    return jsonify(error="Database operation failed"), 503
