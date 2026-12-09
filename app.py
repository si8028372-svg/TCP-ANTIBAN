
import os
import re
import sqlite3
import secrets
import subprocess
import signal
import sys
import time
import shutil
import zipfile

from pathlib import Path
from functools import wraps
from flask import (
    Flask, request, redirect, url_for, session,
    flash, render_template, send_file, abort
)

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
USERS = DATA / "users"
DEFAULT_FILES = DATA / "default_files"
DB = DATA / "panel.db"

DATA.mkdir(exist_ok=True)
USERS.mkdir(exist_ok=True)
DEFAULT_FILES.mkdir(exist_ok=True)

app = Flask(__name__)
app.secret_key = os.environ.get(
    "PANEL_SECRET", secrets.token_hex(32)
)

app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    MAX_CONTENT_LENGTH=20 * 1024 * 1024
)


# ---------------- DATABASE ----------------

def db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    with db() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS users(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                is_admin INTEGER NOT NULL DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS servers(
                user_id INTEGER PRIMARY KEY,
                pid INTEGER,
                status TEXT DEFAULT 'STOPPED',
                script TEXT,
                started_at REAL,
                log_file TEXT
            )
        """)

        count = con.execute(
            "SELECT COUNT(*) FROM users"
        ).fetchone()[0]

        if count == 0:
            from werkzeug.security import generate_password_hash

            username = os.environ.get(
                "PANEL_ADMIN_USER", "admin"
            )

            password = os.environ.get(
                "PANEL_ADMIN_PASSWORD", "ChangeMe123!"
            )

            con.execute(
                """
                INSERT INTO users(username,password_hash,is_admin)
                VALUES(?,?,1)
                """,
                (username, generate_password_hash(password))
            )


# ---------------- USER FILES ----------------

def user_dir(uid):
    p = USERS / str(uid)
    p.mkdir(parents=True, exist_ok=True)
    return p


def safe_user_path(uid, rel=""):
    base = user_dir(uid).resolve()
    target = (base / rel).resolve()

    if target != base and base not in target.parents:
        abort(403)

    return target


def copy_default_files(uid):
    destination = user_dir(uid)

    def copy_tree_missing(source_dir, target_dir):
        target_dir.mkdir(parents=True, exist_ok=True)

        for source in source_dir.iterdir():
            if source.is_symlink():
                continue

            target = target_dir / source.name

            if source.is_dir():
                copy_tree_missing(source, target)

            elif source.is_file() and not target.exists():
                target.parent.mkdir(
                    parents=True, exist_ok=True
                )
                shutil.copy2(source, target)

    copy_tree_missing(DEFAULT_FILES, destination)


def valid_name(name):
    return (
        bool(re.fullmatch(
            r"[A-Za-z0-9_.-]{1,64}", name or ""
        ))
        and name not in (".", "..")
    )


# ---------------- LOGIN ----------------

def current_user():
    if not session.get("uid"):
        return None

    with db() as con:
        return con.execute(
            "SELECT * FROM users WHERE id=?",
            (session["uid"],)
        ).fetchone()


def login_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not current_user():
            return redirect(url_for("login"))

        return fn(*args, **kwargs)

    return wrapped


# ---------------- SERVER PROCESS ----------------

def server_row(uid):
    with db() as con:
        row = con.execute(
            "SELECT * FROM servers WHERE user_id=?",
            (uid,)
        ).fetchone()

    if row and row["pid"]:
        try:
            os.kill(row["pid"], 0)
            return row

        except OSError:
            with db() as con:
                con.execute(
                    """
                    UPDATE servers
                    SET pid=NULL,status='STOPPED'
                    WHERE user_id=?
                    """,
                    (uid,)
                )

    return row


def stop_process(uid):
    row = server_row(uid)

    if not row or not row["pid"]:
        return

    try:
        os.killpg(
            os.getpgid(row["pid"]),
            signal.SIGTERM
        )

        for _ in range(20):
            try:
                os.kill(row["pid"], 0)
                time.sleep(0.15)

            except OSError:
                break

        else:
            os.killpg(
                os.getpgid(row["pid"]),
                signal.SIGKILL
            )

    except (ProcessLookupError, PermissionError, OSError):
        pass

    with db() as con:
        con.execute(
            """
            UPDATE servers
            SET pid=NULL,status='STOPPED'
            WHERE user_id=?
            """,
            (uid,)
        )


# ---------------- MAIN ROUTES ----------------

@app.route("/")
def index():
    if current_user():
        return redirect(url_for("dashboard"))

    return redirect(url_for("login"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get(
            "username", ""
        ).strip()

        password = request.form.get("password", "")

        if not re.fullmatch(
            r"[A-Za-z0-9_]{3,24}", username
        ):
            flash(
                "Username: 3-24 letters, numbers or underscore."
            )

        elif len(password) < 10:
            flash(
                "Password must be at least 10 characters."
            )

        else:
            from werkzeug.security import generate_password_hash

            try:
                with db() as con:
                    cur = con.execute(
                        """
                        INSERT INTO users(username,password_hash)
                        VALUES(?,?)
                        """,
                        (
                            username,
                            generate_password_hash(password)
                        )
                    )

                    new_user_id = cur.lastrowid

                copy_default_files(new_user_id)

                flash(
                    "Account created. Default files added."
                )

                return redirect(url_for("login"))

            except sqlite3.IntegrityError:
                flash("Username already exists.")

    return render_template(
        "auth.html", mode="register"
    )


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        from werkzeug.security import check_password_hash

        with db() as con:
            u = con.execute(
                "SELECT * FROM users WHERE username=?",
                (
                    request.form.get(
                        "username", ""
                    ).strip(),
                )
            ).fetchone()

        if u and check_password_hash(
            u["password_hash"],
            request.form.get("password", "")
        ):
            session.clear()
            session["uid"] = u["id"]

            return redirect(url_for("dashboard"))

        flash("Invalid username or password.")

    return render_template(
        "auth.html", mode="login"
    )


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# ---------------- DASHBOARD ----------------

@app.route("/dashboard")
@login_required
def dashboard():
    u = current_user()

    copy_default_files(u["id"])

    row = server_row(u["id"])

    files = sorted(
        p.name
        for p in user_dir(u["id"]).iterdir()
        if p.is_file() and not p.is_symlink()
    )

    folders = sorted(
        p.name
        for p in user_dir(u["id"]).iterdir()
        if p.is_dir() and not p.is_symlink()
    )

    return render_template(
        "dashboard.html",
        user=u,
        server=row,
        files=files,
        folders=folders
    )


# ---------------- FILE VIEW ----------------

@app.route("/file/<name>")
@login_required
def view_file(name):
    if not current_user()["is_admin"]:
        abort(403)

    if not valid_name(name) or not name.endswith(".py"):
        abort(404)

    p = user_dir(current_user()["id"]) / name

    if not p.is_file() or p.is_symlink():
        abort(404)

    return render_template(
        "file.html",
        name=name,
        content=p.read_text(errors="replace")[:50000]
    )


# ---------------- FOLDERS ----------------

@app.route("/folder/create", methods=["POST"])
@login_required
def create_folder():
    name = request.form.get("name", "").strip()

    if not valid_name(name):
        flash("Invalid folder name.")

    else:
        target = safe_user_path(
            current_user()["id"], name
        )

        if target.exists():
            flash("That name already exists.")

        else:
            target.mkdir(parents=False)
            flash("Folder created.")

    return redirect(url_for("dashboard"))


@app.route("/folder/<path:name>")
@login_required
def open_folder(name):
    folder = safe_user_path(
        current_user()["id"], name
    )

    if not folder.is_dir() or folder.is_symlink():
        abort(404)

    entries = sorted(
        [
            (x.name, x.is_dir())
            for x in folder.iterdir()
            if not x.is_symlink()
        ]
    )

    return render_template(
        "folder.html",
        name=name,
        entries=entries
    )


@app.route("/folder/delete/<path:name>", methods=["POST"])
@login_required
def delete_folder(name):
    folder = safe_user_path(
        current_user()["id"], name
    )

    if folder.is_dir() and not folder.is_symlink():
        shutil.rmtree(folder)
        flash("Folder and contents deleted.")

    return redirect(url_for("dashboard"))


# ---------------- ZIP FILES ----------------

@app.route("/zip/create", methods=["POST"])
@login_required
def create_zip():
    names = request.form.getlist("items")

    if not names:
        flash("Select files or folders first.")
        return redirect(url_for("dashboard"))

    uid = current_user()["id"]

    dest = safe_user_path(uid, "project.zip")

    try:
        with zipfile.ZipFile(
            dest, "w", zipfile.ZIP_DEFLATED
        ) as zf:

            for name in names:
                item = safe_user_path(uid, name)

                if not item.exists() or item.is_symlink():
                    continue

                if item.is_file():
                    zf.write(
                        item,
                        item.relative_to(user_dir(uid))
                    )

                else:
                    for child in item.rglob("*"):
                        if (
                            child.is_file()
                            and not child.is_symlink()
                        ):
                            zf.write(
                                child,
                                child.relative_to(user_dir(uid))
                            )

        flash("ZIP created: project.zip")

    except Exception as e:
        flash("ZIP creation failed: " + str(e)[:120])

    return redirect(url_for("dashboard"))


@app.route("/zip/extract/<name>", methods=["POST"])
@login_required
def extract_zip(name):
    uid = current_user()["id"]

    archive = safe_user_path(uid, name)

    if (
        not archive.is_file()
        or archive.suffix.lower() != ".zip"
        or archive.is_symlink()
    ):
        abort(404)

    target = safe_user_path(
        uid, archive.stem + "_extracted"
    )

    target.mkdir(exist_ok=True)

    try:
        with zipfile.ZipFile(archive) as zf:
            for member in zf.infolist():
                dest = (target / member.filename).resolve()

                if dest != target and target not in dest.parents:
                    continue

                if member.is_dir():
                    dest.mkdir(
                        parents=True, exist_ok=True
                    )

                else:
                    dest.parent.mkdir(
                        parents=True, exist_ok=True
                    )

                    with zf.open(member) as r:
                        with open(dest, "wb") as w:
                            shutil.copyfileobj(r, w)

        flash("ZIP extracted.")

    except zipfile.BadZipFile:
        flash("Invalid ZIP file.")

    return redirect(url_for("dashboard"))



# ---------------- CREDENTIALS ----------------

@app.route("/credentials", methods=["GET", "POST"])
@login_required
def edit_credentials():
    uid = current_user()["id"]
    folder = user_dir(uid)

    # Always edit main.py
    main_file = folder / "main.py"

    if not main_file.is_file() or main_file.is_symlink():
        flash("main.py not found in your account files.")
        return redirect(url_for("dashboard"))

    from flask import render_template_string

    # Match the exact variables in main.py:
    # Uid = 'uid'
    # Pw = 'pass'

    patterns = {
        "uid": re.compile(
            r"""(?m)^(\s*Uid\s*=\s*)(['"])(.*?)\2(\s*(?:#.*)?)$"""
        ),
        "pw": re.compile(
            r"""(?m)^(\s*Pw\s*=\s*)(['"])(.*?)\2(\s*(?:#.*)?)$"""
        ),
    }

    def get_matches(source):
        return {
            key: pattern.search(source)
            for key, pattern in patterns.items()
        }

    try:
        source = main_file.read_text(
            encoding="utf-8",
            errors="replace"
        )
    except OSError:
        flash("Could not read main.py.")
        return redirect(url_for("dashboard"))

    matches = get_matches(source)

    if any(match is None for match in matches.values()):
        flash("Uid or Pw variable not found in main.py.")
        return redirect(url_for("dashboard"))

    if request.method == "POST":

        new_uid = request.form.get("uid", "").strip()
        new_pw = request.form.get("pw", "")

        if not new_uid or len(new_uid) > 64:
            flash("Invalid UID.")

        elif any(ch in new_uid for ch in "\r\n"):
            flash("Invalid UID format.")

        elif not new_pw or len(new_pw) > 512:
            flash("Invalid password.")

        elif any(ch in new_pw for ch in "\r\n"):
            flash("Invalid password format.")

        else:
            try:
                # Re-read before writing
                source = main_file.read_text(
                    encoding="utf-8",
                    errors="replace"
                )

                matches = get_matches(source)

                if any(match is None for match in matches.values()):
                    flash("Variables changed. Update cancelled.")
                    return redirect(url_for("edit_credentials"))

                values = {
                    "uid": new_uid,
                    "pw": new_pw,
                }

                updated = source
                replacements = []

                for key, pattern in patterns.items():
                    found = matches[key]

                    new_line = (
                        found.group(1)
                        + repr(values[key])
                        + found.group(4)
                    )

                    replacements.append(
                        (found.start(), found.end(), new_line)
                    )

                # Replace bottom-up
                for begin, finish, new_line in sorted(
                    replacements,
                    reverse=True
                ):
                    updated = (
                        updated[:begin]
                        + new_line
                        + updated[finish:]
                    )

                # Atomic write
                temp_file = main_file.with_name(
                    "main.py.tmp"
                )

                temp_file.write_text(
                    updated,
                    encoding="utf-8"
                )

                temp_file.replace(main_file)

                flash("UID and Password updated successfully.")

                return redirect(url_for("dashboard"))

            except OSError as e:
                flash("Update failed: " + str(e)[:120])

    return render_template_string(
        """
        <!DOCTYPE html>
        <html lang="en">
        <head>
            <meta charset="UTF-8">
            <meta name="viewport"
                  content="width=device-width, initial-scale=1">

            <title>Bot Credentials</title>

            <style>
                * {
                    box-sizing: border-box;
                }

                body {
                    margin: 0;
                    min-height: 100vh;
                    padding: 20px;
                    display: grid;
                    place-items: center;
                    background: #0b1020;
                    color: #eef2ff;
                    font-family: system-ui, sans-serif;
                }

                .panel {
                    width: 100%;
                    max-width: 440px;
                    padding: 25px;
                    border-radius: 20px;
                    background: #151d33;
                    border: 1px solid #2b3858;
                }

                h2 {
                    margin-top: 0;
                }

                label {
                    display: block;
                    margin: 18px 0 8px;
                }

                input {
                    width: 100%;
                    padding: 13px;
                    border-radius: 10px;
                    border: 1px solid #394969;
                    background: #0d1529;
                    color: white;
                    font-size: 15px;
                }

                button {
                    width: 100%;
                    margin-top: 22px;
                    padding: 14px;
                    border: none;
                    border-radius: 12px;
                    background: linear-gradient(
                        110deg,
                        #38bdf8,
                        #818cf8,
                        #c084fc
                    );
                    color: white;
                    font-weight: 700;
                    cursor: pointer;
                }

                a {
                    display: block;
                    margin-top: 18px;
                    color: #38bdf8;
                    text-align: center;
                    text-decoration: none;
                }

                .note {
                    margin-top: 12px;
                    font-size: 12px;
                    color: #aab6d3;
                }
            </style>
        </head>

        <body>
            <main class="panel">
                <h2>Bot Credentials</h2>

                <p>Update main.py login information.</p>

                <form method="POST">

                    <label for="uid">Bot UID</label>

                    <input
                        id="uid"
                        name="uid"
                        value="{{ current_uid }}"
                        maxlength="64"
                        required
                    >

                    <label for="pw">Bot Password</label>

                    <input
                        id="pw"
                        name="pw"
                        type="password"
                        placeholder="Enter new password"
                        maxlength="512"
                        autocomplete="new-password"
                        required
                    >

                    <button type="submit">
                        Save Credentials
                    </button>

                    <div class="note">
                        Password is not displayed.
                        Enter a new password to update it.
                    </div>

                </form>

                <a href="{{ url_for('dashboard') }}">
                    Back to Dashboard
                </a>
            </main>
        </body>
        </html>
        """,
        current_uid=matches["uid"].group(3)
    )


# ---------------- DELETE FILE ----------------

@app.route("/delete/<name>", methods=["POST"])
@login_required
def delete_file(name):
    if not current_user()["is_admin"]:
        abort(403)

    if not valid_name(name):
        abort(404)

    uid = current_user()["id"]

    row = server_row(uid)

    p = safe_user_path(uid, name)

    if row and row["script"] == name and row["pid"]:
        flash("Stop the running server first.")

    elif p.is_file() and not p.is_symlink():
        p.unlink()
        flash("File deleted.")

    return redirect(url_for("dashboard"))


# ---------------- START MAIN.PY ----------------

@app.route("/start", methods=["POST"])
@login_required
def start():
    uid = current_user()["id"]

    # Default entry point: always run main.py
    script = "main.py"

    p = user_dir(uid) / script

    if not p.is_file() or p.is_symlink():
        flash("main.py not found.")
        return redirect(url_for("dashboard"))

    old = server_row(uid)

    if old and old["pid"]:
        flash("A process is already running.")
        return redirect(url_for("dashboard"))

    log = user_dir(uid) / "console.log"

    try:
        with open(log, "ab") as out:
            proc = subprocess.Popen(
                [sys.executable, "-u", str(p)],
                cwd=str(user_dir(uid)),
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=subprocess.STDOUT,
                start_new_session=True,
                close_fds=True
            )

        with db() as con:
            con.execute(
                """
                INSERT INTO servers(
                    user_id,pid,status,script,started_at,log_file
                )
                VALUES(?,?,'RUNNING',?,?,?)

                ON CONFLICT(user_id) DO UPDATE SET
                    pid=excluded.pid,
                    status='RUNNING',
                    script=excluded.script,
                    started_at=excluded.started_at,
                    log_file=excluded.log_file
                """,
                (
                    uid,
                    proc.pid,
                    script,
                    time.time(),
                    str(log)
                )
            )

        flash("main.py started.")

    except Exception as e:
        flash("Could not start: " + str(e)[:160])

    return redirect(url_for("dashboard"))


# ---------------- STOP ----------------

@app.route("/stop", methods=["POST"])
@login_required
def stop():
    stop_process(current_user()["id"])

    flash("Stop command sent.")

    return redirect(url_for("dashboard"))


# ---------------- RESTART ----------------

@app.route("/restart", methods=["POST"])
@login_required
def restart():
    uid = current_user()["id"]

    stop_process(uid)

    # Restart always uses the default main.py.
    return redirect(url_for("start"))


# ---------------- CONSOLE ----------------

@app.route("/console")
@login_required
def console():
    p = user_dir(
        current_user()["id"]
    ) / "console.log"

    content = (
        p.read_text(errors="replace")[-20000:]
        if p.exists()
        else "No logs yet."
    )

    return render_template(
        "console.html",
        content=content
    )


# ---------------- ADMIN ----------------

@app.route("/admin")
@login_required
def admin():
    u = current_user()

    if not u["is_admin"]:
        abort(403)

    with db() as con:
        users = con.execute(
            """
            SELECT id,username,is_admin,created_at
            FROM users ORDER BY id
            """
        ).fetchall()

    default_files = sorted(
        p.name
        for p in DEFAULT_FILES.iterdir()
        if (
            p.is_file()
            and not p.is_symlink()
            and p.suffix.lower() == ".py"
        )
    )

    return render_template(
        "admin.html",
        users=users,
        default_files=default_files
    )


@app.route(
    "/admin/default-files/upload",
    methods=["POST"]
)
@login_required
def admin_upload_defaults():
    if not current_user()["is_admin"]:
        abort(403)

    uploads = request.files.getlist("files")

    saved = []
    skipped = []

    for f in uploads:
        name = (f.filename or "").strip()

        if not name:
            continue

        if (
            not valid_name(name)
            or not name.endswith(".py")
        ):
            skipped.append(name)
            continue

        target = DEFAULT_FILES / name

        if target.exists():
            skipped.append(name)
            continue

        f.save(target)
        saved.append(name)

    if saved:
        flash(
            f"Added {len(saved)} default file(s)."
        )

    if skipped:
        flash(
            f"Skipped {len(skipped)} file(s)."
        )

    if not saved and not skipped:
        flash("Choose one or more .py files.")

    return redirect(url_for("admin"))


@app.route(
    "/admin/default-files/delete/<name>",
    methods=["POST"]
)
@login_required
def admin_delete_default(name):
    if not current_user()["is_admin"]:
        abort(403)

    if (
        not valid_name(name)
        or not name.endswith(".py")
    ):
        abort(404)

    target = DEFAULT_FILES / name

    if target.is_file() and not target.is_symlink():
        target.unlink()
        flash("Default file deleted.")

    return redirect(url_for("admin"))


@app.route(
    "/admin/delete/<int:uid>",
    methods=["POST"]
)
@login_required
def admin_delete(uid):
    if (
        not current_user()["is_admin"]
        or uid == current_user()["id"]
    ):
        abort(403)

    stop_process(uid)

    with db() as con:
        con.execute(
            "DELETE FROM servers WHERE user_id=?",
            (uid,)
        )

        con.execute(
            "DELETE FROM users WHERE id=?",
            (uid,)
        )

    shutil.rmtree(
        USERS / str(uid),
        ignore_errors=True
    )

    flash("User deleted.")

    return redirect(url_for("admin"))


# ---------------- ERROR HANDLER ----------------

@app.errorhandler(403)
def forbidden(_):
    return "403 - Access denied", 403


# ---------------- PORT CONFIGURATION ----------------

# Initialize database for direct Python starts and WSGI imports.
init_db()


if __name__ == "__main__":

    # Hosting provider assigned port
    host = os.environ.get(
        "PANEL_HOST", "0.0.0.0"
    )

    port = int(
        os.environ.get(
            "PORT",
            os.environ.get("PANEL_PORT", "5001")
        )
    )

    app.run(
        host=host,
        port=port,
        debug=False
    )
