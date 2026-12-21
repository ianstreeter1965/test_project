import json
import os
import sqlite3
from datetime import date, datetime, time, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


ROOT = Path(__file__).resolve().parent
DATABASE = Path(os.environ.get("TIME_LOG_DB", ROOT / "time_log.sqlite3"))
LOOKUPS = {"users", "projects", "activities"}
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def connect():
    db = sqlite3.connect(DATABASE)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def initialize():
    with connect() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE
            );
            CREATE TABLE IF NOT EXISTS projects (
                id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE,
                category TEXT NOT NULL CHECK (category IN ('Capex', 'Opex'))
            );
            CREATE TABLE IF NOT EXISTS activities (
                id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE
            );
            CREATE TABLE IF NOT EXISTS entries (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id),
                entry_date TEXT NOT NULL, day_of_week TEXT NOT NULL,
                start_time TEXT NOT NULL, end_time TEXT NOT NULL,
                minutes INTEGER NOT NULL,
                project_id INTEGER NOT NULL REFERENCES projects(id),
                activity_id INTEGER NOT NULL REFERENCES activities(id),
                notes TEXT NOT NULL
            );
        """)


def rows(cursor):
    return [dict(row) for row in cursor]


def create_lookup(db, kind, data):
    if kind not in LOOKUPS:
        raise ValueError("Unknown lookup list.")
    name = data.get("name")
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 120:
        raise ValueError("Enter a name of at most 120 characters.")
    name = name.strip()
    if kind == "projects":
        category = data.get("category")
        if category not in ("Capex", "Opex"):
            raise ValueError("Select Capex or Opex.")
        db.execute("INSERT INTO projects (name, category) VALUES (?, ?)", (name, category))
    else:
        db.execute(f"INSERT INTO {kind} (name) VALUES (?)", (name,))


def create_entry(db, data):
    try:
        entry_date = date.fromisoformat(data["date"])
        if entry_date.isoformat() != data["date"]:
            raise ValueError
        start = time.fromisoformat(data["start_time"])
        end = time.fromisoformat(data["end_time"])
        if start.strftime("%H:%M") != data["start_time"] or end.strftime("%H:%M") != data["end_time"]:
            raise ValueError
        day = data["day_of_week"]
        if day not in DAYS:
            raise ValueError
        ids = [data[key] for key in ("user_id", "project_id", "activity_id")]
        if any(isinstance(value, bool) or not isinstance(value, int) or value <= 0 for value in ids):
            raise ValueError
        notes = data.get("notes", "")
        if not isinstance(notes, str) or len(notes) > 5000:
            raise ValueError
    except (KeyError, TypeError, ValueError):
        raise ValueError("Please enter valid values for all required fields.") from None
    start_minutes = start.hour * 60 + start.minute
    end_minutes = end.hour * 60 + end.minute
    minutes = (end_minutes - start_minutes) % (24 * 60)
    db.execute("""
        INSERT INTO entries (user_id, entry_date, day_of_week, start_time, end_time,
                             minutes, project_id, activity_id, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (ids[0], entry_date.isoformat(), day, data["start_time"], data["end_time"],
          minutes, ids[1], ids[2], notes))


def entries(db):
    return rows(db.execute("""
        SELECT e.id, u.name AS user, e.entry_date, e.day_of_week, e.start_time,
               e.end_time, e.minutes, p.name AS project, p.category,
               a.name AS activity, e.notes
        FROM entries e JOIN users u ON u.id = e.user_id
        JOIN projects p ON p.id = e.project_id
        JOIN activities a ON a.id = e.activity_id
        ORDER BY e.entry_date DESC, e.start_time DESC, e.id DESC
    """))


def summary(db, week, user_id=None):
    try:
        selected = date.fromisoformat(week)
        if selected.isoformat() != week:
            raise ValueError
        monday = selected - timedelta(days=selected.weekday())
        sunday = monday + timedelta(days=6)
    except (TypeError, ValueError, OverflowError):
        raise ValueError("Enter a valid week date.") from None
    query = """
        SELECT e.entry_date, e.day_of_week, p.name AS project, p.category,
               a.name AS activity, SUM(e.minutes) AS minutes
        FROM entries e JOIN projects p ON p.id = e.project_id
        JOIN activities a ON a.id = e.activity_id
        WHERE e.entry_date BETWEEN ? AND ?
    """
    params = [monday.isoformat(), sunday.isoformat()]
    if user_id is not None:
        if not user_id.isascii() or not user_id.isdecimal() or int(user_id) <= 0:
            raise ValueError("Select a valid user.")
        query += " AND e.user_id = ?"
        params.append(int(user_id))
    query += """
        GROUP BY e.entry_date, e.day_of_week, p.id, a.id
        ORDER BY e.entry_date, p.name COLLATE NOCASE, a.name COLLATE NOCASE
    """
    return {"start": monday.isoformat(), "end": sunday.isoformat(),
            "items": rows(db.execute(query, params))}


class Handler(BaseHTTPRequestHandler):
    def valid_host(self):
        return self.headers.get("Host", "") in (
            f"localhost:{self.server.server_port}", f"127.0.0.1:{self.server.server_port}"
        )

    def send_json(self, status, data):
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self.valid_host():
            self.send_json(403, {"error": "Invalid host."})
            return
        parsed = urlsplit(self.path)
        static = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
                  "/style.css": ("style.css", "text/css")}
        if parsed.path in static:
            filename, content_type = static[parsed.path]
            body = (ROOT / filename).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", f"{content_type}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)
            return
        try:
            with connect() as db:
                if parsed.path == "/api/lookups":
                    result = {kind: rows(db.execute(f"SELECT * FROM {kind} ORDER BY name COLLATE NOCASE"))
                              for kind in sorted(LOOKUPS)}
                elif parsed.path == "/api/entries":
                    result = entries(db)
                elif parsed.path == "/api/summary":
                    query = parse_qs(parsed.query)
                    result = summary(db, query.get("week", [""])[0], query.get("user_id", [None])[0])
                else:
                    self.send_json(404, {"error": "Not found."})
                    return
            self.send_json(200, result)
        except ValueError as exc:
            self.send_json(400, {"error": str(exc)})

    def do_POST(self):
        # JSON and a same-origin check prevent cross-site form submissions to the local server.
        host = self.headers.get("Host", "")
        if (not self.valid_host() or self.headers.get("Origin") != f"http://{host}"
                or self.headers.get_content_type() != "application/json"):
            self.send_json(403, {"error": "Invalid request origin or content type."})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 16384:
                raise ValueError("Invalid request size.")
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError("Expected a JSON object.")
            path = urlsplit(self.path).path
            with connect() as db:
                if path == "/api/entries":
                    create_entry(db, data)
                elif path.startswith("/api/lookups/"):
                    create_lookup(db, path.removeprefix("/api/lookups/"), data)
                else:
                    self.send_json(404, {"error": "Not found."})
                    return
            self.send_json(201, {"ok": True})
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            self.send_json(400, {"error": str(exc)})
        except sqlite3.IntegrityError:
            self.send_json(400, {"error": "The name already exists or a selected item is invalid."})


if __name__ == "__main__":
    initialize()
    server = ThreadingHTTPServer(("127.0.0.1", 8000), Handler)
    print("Time logger running at http://127.0.0.1:8000", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
