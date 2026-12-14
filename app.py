import os
import secrets
import sqlite3
from datetime import datetime
from functools import wraps
from urllib.parse import quote

from flask import Flask, abort, flash, redirect, render_template, request, session, url_for

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:
    psycopg = None
    dict_row = None

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "change-this-before-deploying")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "change-me")
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
DATABASE = os.environ.get("DATABASE_PATH", "rsvp.db")


class DatabaseConnection:
    """Small adapter so the same parameterized queries work on SQLite and PostgreSQL."""
    def __init__(self):
        self.is_postgres = bool(DATABASE_URL)
        if self.is_postgres:
            if psycopg is None:
                raise RuntimeError("PostgreSQL support is missing. Install psycopg[binary].")
            self.connection = psycopg.connect(DATABASE_URL, row_factory=dict_row)
        else:
            self.connection = sqlite3.connect(DATABASE)
            self.connection.row_factory = sqlite3.Row

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        try:
            if exc_type:
                self.connection.rollback()
            else:
                self.connection.commit()
        finally:
            self.connection.close()

    def execute(self, sql, params=()):
        if self.is_postgres:
            sql = sql.replace("?", "%s")
        return self.connection.execute(sql, params)


def db():
    return DatabaseConnection()


def init_db():
    with db() as conn:
        if conn.is_postgres:
            conn.execute("""
            CREATE TABLE IF NOT EXISTS events (
                id BIGSERIAL PRIMARY KEY,
                title TEXT NOT NULL,
                description TEXT DEFAULT '',
                event_date TEXT NOT NULL,
                event_time TEXT NOT NULL,
                location TEXT NOT NULL,
                public_token TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL
            )
            """)
            conn.execute("""
            CREATE TABLE IF NOT EXISTS responses (
                id BIGSERIAL PRIMARY KEY,
                event_id BIGINT NOT NULL REFERENCES events(id) ON DELETE CASCADE,
                guest_name TEXT NOT NULL,
                attendance TEXT NOT NULL CHECK(attendance IN ('yes','no','maybe')),
                party_size INTEGER NOT NULL DEFAULT 1,
                message TEXT DEFAULT '',
                updated_at TEXT NOT NULL,
                UNIQUE(event_id, guest_name)
            )
            """)
        else:
            conn.execute("""
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT DEFAULT '',
                event_date TEXT NOT NULL,
                event_time TEXT NOT NULL,
                location TEXT NOT NULL,
                public_token TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL
            )
            """)
            conn.execute("""
            CREATE TABLE IF NOT EXISTS responses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
                guest_name TEXT NOT NULL,
                attendance TEXT NOT NULL CHECK(attendance IN ('yes','no','maybe')),
                party_size INTEGER NOT NULL DEFAULT 1,
                message TEXT DEFAULT '',
                updated_at TEXT NOT NULL,
                UNIQUE(event_id, guest_name)
            )
            """)


def admin_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not session.get("admin"):
            return redirect(url_for("login", next=request.path))
        return fn(*args, **kwargs)
    return wrapped


@app.template_filter("pretty_date")
def pretty_date(value):
    try:
        return datetime.strptime(value, "%Y-%m-%d").strftime("%A, %B %-d, %Y")
    except ValueError:
        return value


@app.route("/")
def index():
    return redirect(url_for("dashboard")) if session.get("admin") else redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        if secrets.compare_digest(request.form.get("password", ""), ADMIN_PASSWORD):
            session["admin"] = True
            return redirect(request.args.get("next") or url_for("dashboard"))
        flash("That password wasn't correct.", "error")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/dashboard")
@admin_required
def dashboard():
    with db() as conn:
        events = conn.execute("""
            SELECT e.*,
              COALESCE(SUM(CASE WHEN r.attendance='yes' THEN 1 ELSE 0 END), 0) AS yes_count,
              COALESCE(SUM(CASE WHEN r.attendance='yes' THEN r.party_size ELSE 0 END), 0) AS headcount,
              COALESCE(SUM(CASE WHEN r.attendance='no' THEN 1 ELSE 0 END), 0) AS no_count,
              COALESCE(SUM(CASE WHEN r.attendance='maybe' THEN 1 ELSE 0 END), 0) AS maybe_count,
              COUNT(r.id) AS response_count
            FROM events e LEFT JOIN responses r ON r.event_id=e.id
            GROUP BY e.id ORDER BY e.event_date ASC, e.id DESC
        """).fetchall()
    today = datetime.utcnow().date().isoformat()
    totals = {
        "events": len(events),
        "upcoming": sum(1 for event in events if event["event_date"] >= today),
        "attending": sum(int(event["headcount"] or 0) for event in events),
        "responses": sum(int(event["response_count"] or 0) for event in events),
        "maybe": sum(int(event["maybe_count"] or 0) for event in events),
    }
    return render_template("dashboard.html", events=events, totals=totals, today=today)


@app.route("/events/new", methods=["GET", "POST"])
@admin_required
def new_event():
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        event_date = request.form.get("event_date", "").strip()
        event_time = request.form.get("event_time", "").strip()
        location = request.form.get("location", "").strip()
        description = request.form.get("description", "").strip()
        if not all([title, event_date, event_time, location]):
            flash("Please complete the event name, date, time, and location.", "error")
            return render_template("event_form.html", event=request.form)
        token = secrets.token_urlsafe(9)
        with db() as conn:
            conn.execute("""INSERT INTO events
                (title, description, event_date, event_time, location, public_token, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (title, description, event_date, event_time, location, token, datetime.utcnow().isoformat()))
        flash("Your event is ready to share!", "success")
        return redirect(url_for("dashboard"))
    return render_template("event_form.html", event=None)


@app.route("/events/<int:event_id>")
@admin_required
def event_detail(event_id):
    with db() as conn:
        event = conn.execute("SELECT * FROM events WHERE id=?", (event_id,)).fetchone()
        if not event:
            abort(404)
        responses = conn.execute("SELECT * FROM responses WHERE event_id=? ORDER BY updated_at DESC", (event_id,)).fetchall()
        totals = conn.execute("""
            SELECT
              SUM(CASE WHEN attendance='yes' THEN 1 ELSE 0 END) yes_count,
              SUM(CASE WHEN attendance='yes' THEN party_size ELSE 0 END) headcount,
              SUM(CASE WHEN attendance='no' THEN 1 ELSE 0 END) no_count,
              SUM(CASE WHEN attendance='maybe' THEN 1 ELSE 0 END) maybe_count
            FROM responses WHERE event_id=?
        """, (event_id,)).fetchone()
    public_url = url_for("public_event", token=event["public_token"], _external=True)
    invite_text = f"You're invited to {event['title']}! {event['event_date']} at {event['event_time']}. Location: {event['location']}. Please RSVP here: {public_url}"
    sms_link = "sms:?&body=" + quote(invite_text)
    return render_template("event_detail.html", event=event, responses=responses, totals=totals,
                           public_url=public_url, sms_link=sms_link)


@app.route("/invite/<token>", methods=["GET", "POST"])
def public_event(token):
    with db() as conn:
        event = conn.execute("SELECT * FROM events WHERE public_token=?", (token,)).fetchone()
        if not event:
            abort(404)
        existing = None
        if request.method == "POST":
            name = request.form.get("guest_name", "").strip()
            attendance = request.form.get("attendance", "")
            message = request.form.get("message", "").strip()
            try:
                party_size = int(request.form.get("party_size", "1"))
            except ValueError:
                party_size = 0
            if not name or attendance not in ("yes", "no", "maybe") or not 1 <= party_size <= 20:
                flash("Please enter your name, choose an RSVP, and select 1–20 people.", "error")
            else:
                if attendance != "yes":
                    party_size = 1
                conn.execute("""
                    INSERT INTO responses (event_id, guest_name, attendance, party_size, message, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(event_id, guest_name) DO UPDATE SET
                      attendance=excluded.attendance, party_size=excluded.party_size,
                      message=excluded.message, updated_at=excluded.updated_at
                """, (event["id"], name, attendance, party_size, message, datetime.utcnow().isoformat()))
                return render_template("thanks.html", event=event, name=name, attendance=attendance)
    return render_template("public_event.html", event=event)


@app.errorhandler(404)
def not_found(_):
    return render_template("404.html"), 404


init_db()

if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
