
import csv
import io
import os
import re
import secrets
import sqlite3
from datetime import date
from functools import wraps
from pathlib import Path

from flask import (
    Flask, render_template, request, jsonify,
    Response, redirect, url_for, session, g, flash
)
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)

DB_FILE = DATA_DIR / "tracker.db"

app.secret_key = os.environ.get("SECRET_KEY") or "local-development-key-change-before-deployment"

app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "0") == "1"
)

STATUSES = ["Applied", "Shortlisted", "Interview", "Offer", "Rejected"]
WORK_MODES = ["Remote", "Hybrid", "On-site"]

JOB_FIELDS = [
    "company", "role", "location", "work_mode", "job_type",
    "salary", "application_date", "deadline", "status",
    "job_link", "contact_person", "contact_email",
    "interview_date", "notes"
]

USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_.-]{3,30}$")


# DATABASE

def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_FILE)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(error=None):
    db = g.pop("db", None)
    if db:
        db.close()


def init_db():
    db = sqlite3.connect(DB_FILE)
    db.execute("PRAGMA foreign_keys = ON")

    db.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT COLLATE BINARY NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS jobs (
            id TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            company TEXT NOT NULL,
            role TEXT NOT NULL,
            location TEXT DEFAULT '',
            work_mode TEXT DEFAULT 'Remote',
            job_type TEXT DEFAULT '',
            salary TEXT DEFAULT '',
            application_date TEXT DEFAULT '',
            deadline TEXT DEFAULT '',
            status TEXT DEFAULT 'Applied',
            job_link TEXT DEFAULT '',
            contact_person TEXT DEFAULT '',
            contact_email TEXT DEFAULT '',
            interview_date TEXT DEFAULT '',
            notes TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY(user_id)
                REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_jobs_user_id
        ON jobs(user_id);
    """)

    db.commit()
    db.close()


init_db()


# CSRF SECURITY

def csrf_value():
    if "_csrf_token" not in session:
        session["_csrf_token"] = secrets.token_urlsafe(32)
    return session["_csrf_token"]


@app.context_processor
def inject_csrf():
    return {"csrf_token": csrf_value}


@app.before_request
def protect_csrf():
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        sent = (
            request.form.get("csrf_token")
            or request.headers.get("X-CSRF-Token")
        )

        expected = session.get("_csrf_token")

        if not expected or not sent or not secrets.compare_digest(expected, sent):
            if request.path.startswith("/api/"):
                return jsonify({"error": "Invalid security token"}), 400

            return "Invalid security token. Refresh and try again.", 400


# LOGIN PROTECTION

def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            if request.path.startswith("/api/"):
                return jsonify({"error": "Please login first"}), 401

            return redirect(url_for("login"))

        return view(*args, **kwargs)

    return wrapped


def current_user_id():
    return session.get("user_id")


# VALIDATION

def validate_job(data, existing=None):
    existing = existing or {}

    if not isinstance(data, dict):
        return None, "Invalid request data"

    job = {
        field: str(data.get(field, existing.get(field, ""))).strip()
        for field in JOB_FIELDS
    }

    if not job["work_mode"]:
        job["work_mode"] = "Remote"

    if not job["status"]:
        job["status"] = "Applied"

    if not job["company"]:
        return None, "Company name is required"

    if not job["role"]:
        return None, "Job role is required"

    if job["status"] not in STATUSES:
        return None, "Invalid application status"

    if job["work_mode"] not in WORK_MODES:
        return None, "Invalid work mode"

    return job, None


# HOME

@app.route("/")
def home():
    if current_user_id():
        return redirect(url_for("dashboard"))

    return redirect(url_for("login"))


# SIGN UP

@app.route("/signup", methods=["GET", "POST"])
def signup():

    if current_user_id():
        return redirect(url_for("dashboard"))

    if request.method == "POST":

        username = request.form.get("username", "")
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")

        if not USERNAME_PATTERN.fullmatch(username):
            flash(
                "Username must be 3-30 characters. Use letters, numbers, dot, underscore or hyphen.",
                "error"
            )
            return render_template(
                "auth.html", mode="signup", username=username
            )

        if len(password) < 10:
            flash("Password must contain at least 10 characters.", "error")
            return render_template(
                "auth.html", mode="signup", username=username
            )

        if password != confirm:
            flash("Passwords do not match.", "error")
            return render_template(
                "auth.html", mode="signup", username=username
            )

        db = get_db()

        try:
            cursor = db.execute(
                """
                INSERT INTO users
                (username, password_hash, created_at)
                VALUES (?, ?, ?)
                """,
                (
                    username,
                    generate_password_hash(password),
                    date.today().isoformat()
                )
            )

            db.commit()

        except sqlite3.IntegrityError:
            flash("Username already exists. Choose another username.", "error")
            return render_template(
                "auth.html", mode="signup", username=username
            )

        session.clear()
        session["user_id"] = cursor.lastrowid
        session["username"] = username
        session.permanent = True

        return redirect(url_for("dashboard"))

    return render_template(
        "auth.html", mode="signup", username=""
    )


# LOGIN

@app.route("/login", methods=["GET", "POST"])
def login():

    if current_user_id():
        return redirect(url_for("dashboard"))

    if request.method == "POST":

        username = request.form.get("username", "")
        password = request.form.get("password", "")

        user = get_db().execute(
            """
            SELECT id, username, password_hash
            FROM users
            WHERE username = ? COLLATE BINARY
            """,
            (username,)
        ).fetchone()

        if not user or not check_password_hash(
            user["password_hash"], password
        ):
            flash("Invalid username or password.", "error")

            return render_template(
                "auth.html", mode="login", username=username
            )

        session.clear()
        session["user_id"] = user["id"]
        session["username"] = user["username"]
        session.permanent = True

        return redirect(url_for("dashboard"))

    return render_template(
        "auth.html", mode="login", username=""
    )


# LOGOUT

@app.route("/logout", methods=["POST"])
@login_required
def logout():

    session.clear()

    return redirect(url_for("login"))


# DASHBOARD

@app.route("/dashboard")
@login_required
def dashboard():

    return render_template(
        "dashboard.html",
        username=session.get("username", "User")
    )


# JOBS API

@app.route("/api/jobs", methods=["GET", "POST"])
@login_required
def jobs_api():

    db = get_db()
    user_id = current_user_id()

    if request.method == "GET":

        sql = "SELECT * FROM jobs WHERE user_id = ?"
        values = [user_id]

        search = request.args.get("q", "").strip().lower()
        status = request.args.get("status", "").strip()
        work_mode = request.args.get("work_mode", "").strip()

        if search:
            sql += " AND (lower(company) LIKE ? OR lower(role) LIKE ?)"
            values.extend([f"%{search}%", f"%{search}%"])

        if status:
            sql += " AND status = ?"
            values.append(status)

        if work_mode:
            sql += " AND work_mode = ?"
            values.append(work_mode)

        sql += " ORDER BY application_date DESC"

        rows = db.execute(sql, values).fetchall()

        return jsonify([dict(row) for row in rows])

    job, error = validate_job(request.get_json(silent=True))

    if error:
        return jsonify({"error": error}), 400

    today = date.today().isoformat()
    job_id = secrets.token_urlsafe(18)

    db.execute(
        f"""
        INSERT INTO jobs
        (id, user_id, {", ".join(JOB_FIELDS)}, created_at, updated_at)
        VALUES ({", ".join(["?"] * (len(JOB_FIELDS) + 4))})
        """,
        [job_id, user_id]
        + [job[field] for field in JOB_FIELDS]
        + [today, today]
    )

    db.commit()

    saved = db.execute(
        "SELECT * FROM jobs WHERE id = ? AND user_id = ?",
        (job_id, user_id)
    ).fetchone()

    return jsonify({
        "message": "Job application added successfully",
        "job": dict(saved)
    }), 201


# EDIT / DELETE

@app.route("/api/jobs/<job_id>", methods=["PUT", "DELETE"])
@login_required
def single_job_api(job_id):

    db = get_db()
    user_id = current_user_id()

    existing_row = db.execute(
        "SELECT * FROM jobs WHERE id = ? AND user_id = ?",
        (job_id, user_id)
    ).fetchone()

    if existing_row is None:
        return jsonify({"error": "Job application not found"}), 404

    if request.method == "DELETE":

        db.execute(
            "DELETE FROM jobs WHERE id = ? AND user_id = ?",
            (job_id, user_id)
        )

        db.commit()

        return jsonify({
            "message": "Job application deleted successfully"
        })

    existing = dict(existing_row)

    updated, error = validate_job(
        request.get_json(silent=True),
        existing
    )

    if error:
        return jsonify({"error": error}), 400

    db.execute(
        f"""
        UPDATE jobs
        SET {", ".join(field + " = ?" for field in JOB_FIELDS)},
            updated_at = ?
        WHERE id = ? AND user_id = ?
        """,
        [updated[field] for field in JOB_FIELDS]
        + [date.today().isoformat(), job_id, user_id]
    )

    db.commit()

    saved = db.execute(
        "SELECT * FROM jobs WHERE id = ? AND user_id = ?",
        (job_id, user_id)
    ).fetchone()

    return jsonify({
        "message": "Job application updated successfully",
        "job": dict(saved)
    })


# STATISTICS

@app.route("/api/stats")
@login_required
def stats_api():

    rows = get_db().execute(
        """
        SELECT status, COUNT(*) AS count
        FROM jobs
        WHERE user_id = ?
        GROUP BY status
        """,
        (current_user_id(),)
    ).fetchall()

    counts = {
        row["status"].lower(): row["count"]
        for row in rows
    }

    return jsonify({
        "total": sum(counts.values()),
        "applied": counts.get("applied", 0),
        "shortlisted": counts.get("shortlisted", 0),
        "interview": counts.get("interview", 0),
        "offer": counts.get("offer", 0),
        "rejected": counts.get("rejected", 0)
    })


# CSV EXPORT

@app.route("/api/export/csv")
@login_required
def export_csv():

    rows = get_db().execute(
        """
        SELECT * FROM jobs
        WHERE user_id = ?
        ORDER BY application_date DESC
        """,
        (current_user_id(),)
    ).fetchall()

    output = io.StringIO()

    writer = csv.DictWriter(
        output,
        fieldnames=JOB_FIELDS
    )

    writer.writeheader()

    for row in rows:
        writer.writerow({
            field: row[field]
            for field in JOB_FIELDS
        })

    return Response(
        "\ufeff" + output.getvalue(),
        mimetype="text/csv",
        headers={
            "Content-Disposition":
            "attachment; filename=job_applications.csv"
        }
    )


# HEALTH CHECK

@app.route("/api/health")
def health_check():

    return jsonify({
        "status": "running",
        "project": "Job Application Tracker"
    })


if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=5055,
        debug=False
    )
