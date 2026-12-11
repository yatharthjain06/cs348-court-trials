"""
CS348 Project - Court Trials backend (Flask + SQLite).

Run:
    pip install -r requirements.txt
    python app.py            # serves on http://localhost:5001

Port 5001 (not Flask's default 5000) because macOS uses 5000 for AirPlay.

Every query uses ? placeholders (parameterized / prepared statements), so
user input is never pasted into the SQL text.

Transactions are started explicitly with transaction() below:
  - writes use BEGIN IMMEDIATE (take the write lock up front),
  - the report uses one read transaction so all its queries see the same data.
"""
import os
import sqlite3
from contextlib import contextmanager

from flask import Flask, g, jsonify, request, send_from_directory
from flask_cors import CORS

HERE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(HERE, "court.db")
# Built Angular app (only used when deployed; see deploy/README).
STATIC_DIR = os.path.join(HERE, "static")

# Allowed values - these mirror the CHECK constraints in schema.sql.
ROLES = ["Prosecutor", "Defense Attorney", "Plaintiff Attorney",
         "Plaintiff", "Defendant", "Witness", "Juror"]
OUTCOMES = ["Pending", "Guilty", "Not Guilty", "Dismissed", "Settled"]

app = Flask(__name__, static_folder=None)
# Allow the Angular dev server (localhost:4200) to call /api/* routes.
CORS(app, resources={r"/api/*": {"origins": "http://localhost:4200"}})


# ---------------------------------------------------------------------
# Database connection: one per request, stored on Flask's `g` object.
# ---------------------------------------------------------------------
def get_db():
    if "db" not in g:
        # isolation_level=None: Python's sqlite3 module will NOT open
        # transactions on its own; we start them explicitly (transaction()).
        # timeout=5: if another connection holds the write lock, wait up to
        # 5 s for it instead of failing at once with "database is locked".
        g.db = sqlite3.connect(DB_PATH, isolation_level=None, timeout=5)
        g.db.row_factory = sqlite3.Row            # rows behave like dicts
        g.db.execute("PRAGMA foreign_keys = ON")  # per-connection in SQLite!
        # WAL (write-ahead log) mode: readers don't block the writer and the
        # writer doesn't block readers; each read transaction sees a fixed
        # snapshot of the database. The setting is stored in the db file.
        g.db.execute("PRAGMA journal_mode = WAL")
    return g.db


@contextmanager
def transaction(db, mode="DEFERRED"):
    """Run a block as ONE transaction: COMMIT if it finishes, ROLLBACK if
    it raises, so it either fully happens or not at all.

    SQLite transactions are SERIALIZABLE: only one write transaction runs
    at a time, and in WAL mode a reader sees one consistent snapshot.
      mode="IMMEDIATE": for writes. Takes the write lock at BEGIN, so two
          users saving at the same moment are queued (the second waits up
          to `timeout`), instead of both reading first and then one failing
          when it tries to upgrade to a write lock.
      mode="DEFERRED":  for read-only work (the report). No lock until the
          first read; never blocks writers in WAL mode.
    `mode` is always one of these fixed strings, never user input.
    """
    assert mode in ("DEFERRED", "IMMEDIATE")
    db.execute(f"BEGIN {mode}")
    try:
        yield db
    except BaseException:
        db.execute("ROLLBACK")
        raise
    else:
        db.execute("COMMIT")


@app.teardown_appcontext
def close_db(exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def rows_to_dicts(rows):
    return [dict(r) for r in rows]


def error(message, status=400):
    return jsonify(error=message), status


# ---------------------------------------------------------------------
# Health check
# ---------------------------------------------------------------------
@app.get("/api/health")
def health():
    return jsonify(status="ok")


# ---------------------------------------------------------------------
# Lookups: data for every drop-down in the UI, read from the database
# (nothing is hard-coded in the frontend).
# ---------------------------------------------------------------------
@app.get("/api/lookups")
def lookups():
    db = get_db()
    cases = db.execute(
        "SELECT case_id, name, type FROM Cases ORDER BY name"
    ).fetchall()
    judges = db.execute(
        """SELECT j.person_id, p.name
           FROM Judge j JOIN Person p ON p.person_id = j.person_id
           ORDER BY p.name"""
    ).fetchall()
    courts = db.execute(
        "SELECT court_id, building FROM Court ORDER BY building"
    ).fetchall()
    # Participants can be anyone who is not a judge.
    people = db.execute(
        """SELECT person_id, name FROM Person
           WHERE person_id NOT IN (SELECT person_id FROM Judge)
           ORDER BY name"""
    ).fetchall()
    # Report "person" filter: only people who appear in at least one trial.
    participants = db.execute(
        """SELECT DISTINCT p.person_id, p.name
           FROM Person p JOIN Members m ON m.person_id = p.person_id
           ORDER BY p.name"""
    ).fetchall()
    case_types = db.execute(
        "SELECT DISTINCT type FROM Cases ORDER BY type"
    ).fetchall()
    return jsonify(
        cases=rows_to_dicts(cases),
        judges=rows_to_dicts(judges),
        courts=rows_to_dicts(courts),
        people=rows_to_dicts(people),
        participants=rows_to_dicts(participants),
        case_types=[r["type"] for r in case_types],
        roles=ROLES,
        outcomes=OUTCOMES,
    )


# ---------------------------------------------------------------------
# Trials - Requirement 1 (create / read / update / delete)
# ---------------------------------------------------------------------
TRIAL_LIST_SQL = """
    SELECT t.trial_id, t.description, t.trial_date, t.start_time,
           t.duration_mins, t.outcome,
           t.case_id,  c.name   AS case_name, c.type AS case_type,
           t.judge_id, p.name   AS judge_name,
           t.court_id, co.building AS court_name,
           (SELECT COUNT(*) FROM Members m
             WHERE m.trial_id = t.trial_id) AS member_count
    FROM Trial t
    JOIN Cases  c  ON c.case_id   = t.case_id
    JOIN Person p  ON p.person_id = t.judge_id
    JOIN Court  co ON co.court_id = t.court_id
"""


@app.get("/api/trials")
def list_trials():
    rows = get_db().execute(
        TRIAL_LIST_SQL + " ORDER BY t.trial_date, t.start_time"
    ).fetchall()
    return jsonify(rows_to_dicts(rows))


@app.get("/api/trials/<int:trial_id>")
def get_trial(trial_id):
    db = get_db()
    trial = db.execute(TRIAL_LIST_SQL + " WHERE t.trial_id = ?",
                       (trial_id,)).fetchone()
    if trial is None:
        return error("Trial not found", 404)
    members = db.execute(
        """SELECT m.person_id, p.name, m.role
           FROM Members m JOIN Person p ON p.person_id = m.person_id
           WHERE m.trial_id = ?
           ORDER BY m.role, p.name""",
        (trial_id,),
    ).fetchall()
    result = dict(trial)
    result["members"] = rows_to_dicts(members)
    return jsonify(result)


def read_trial_body():
    """Validate the JSON body for create/update. Returns (fields, members)."""
    data = request.get_json(silent=True) or {}
    required = ["case_id", "judge_id", "court_id",
                "trial_date", "start_time", "duration_mins"]
    missing = [f for f in required if data.get(f) in (None, "")]
    if missing:
        raise ValueError("Missing required fields: " + ", ".join(missing))

    fields = {
        "case_id": int(data["case_id"]),
        "judge_id": int(data["judge_id"]),
        "court_id": int(data["court_id"]),
        "description": (data.get("description") or "").strip() or None,
        "trial_date": data["trial_date"],
        "start_time": data["start_time"],
        "duration_mins": int(data["duration_mins"]),
        "outcome": data.get("outcome") or "Pending",
    }

    members = []
    seen = set()
    for m in data.get("members", []):
        pid = int(m["person_id"])
        if pid in seen:
            raise ValueError("A person can only have one role per trial")
        seen.add(pid)
        members.append((pid, m["role"]))
    return fields, members


def replace_members(db, trial_id, members):
    """Make Members for this trial match the given list exactly."""
    db.execute("DELETE FROM Members WHERE trial_id = ?", (trial_id,))
    db.executemany(
        "INSERT INTO Members (trial_id, person_id, role) VALUES (?, ?, ?)",
        [(trial_id, pid, role) for pid, role in members],
    )


@app.post("/api/trials")
def create_trial():
    try:
        f, members = read_trial_body()
    except (ValueError, KeyError, TypeError) as e:
        return error(str(e))

    db = get_db()
    try:
        # One transaction: commit if everything succeeds, roll back the
        # trial AND its members if anything fails (e.g. a bad role).
        with transaction(db, "IMMEDIATE"):
            cur = db.execute(
                """INSERT INTO Trial (case_id, judge_id, court_id, description,
                                      trial_date, start_time, duration_mins, outcome)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (f["case_id"], f["judge_id"], f["court_id"], f["description"],
                 f["trial_date"], f["start_time"], f["duration_mins"], f["outcome"]),
            )
            trial_id = cur.lastrowid
            replace_members(db, trial_id, members)
    except sqlite3.IntegrityError as e:
        return error(f"Database rejected the trial: {e}")
    except sqlite3.OperationalError:
        # Another user held the write lock longer than the 5 s timeout.
        return error("The database is busy, please try again.", 503)
    return jsonify(trial_id=trial_id), 201


@app.put("/api/trials/<int:trial_id>")
def update_trial(trial_id):
    try:
        f, members = read_trial_body()
    except (ValueError, KeyError, TypeError) as e:
        return error(str(e))

    db = get_db()
    try:
        # UPDATE Trial + replace its Members rows: all or nothing.
        with transaction(db, "IMMEDIATE"):
            cur = db.execute(
                """UPDATE Trial
                   SET case_id = ?, judge_id = ?, court_id = ?, description = ?,
                       trial_date = ?, start_time = ?, duration_mins = ?, outcome = ?
                   WHERE trial_id = ?""",
                (f["case_id"], f["judge_id"], f["court_id"], f["description"],
                 f["trial_date"], f["start_time"], f["duration_mins"], f["outcome"],
                 trial_id),
            )
            if cur.rowcount == 0:
                return error("Trial not found", 404)
            replace_members(db, trial_id, members)
    except sqlite3.IntegrityError as e:
        return error(f"Database rejected the update: {e}")
    except sqlite3.OperationalError:
        # Another user held the write lock longer than the 5 s timeout.
        return error("The database is busy, please try again.", 503)
    return jsonify(trial_id=trial_id)


@app.delete("/api/trials/<int:trial_id>")
def delete_trial(trial_id):
    db = get_db()
    try:
        with transaction(db, "IMMEDIATE"):
            # Members rows are removed automatically by ON DELETE CASCADE,
            # inside this same transaction.
            cur = db.execute("DELETE FROM Trial WHERE trial_id = ?", (trial_id,))
    except sqlite3.OperationalError:
        # Another user held the write lock longer than the 5 s timeout.
        return error("The database is busy, please try again.", 503)
    if cur.rowcount == 0:
        return error("Trial not found", 404)
    return jsonify(deleted=trial_id)


# ---------------------------------------------------------------------
# Report - Requirement 2
#
# GET /api/report?date_from=&date_to=&case_id=&case_type=&judge_id=
#                 &court_id=&outcome=&min_mins=&max_mins=&desc=&person_id=
# Every filter is optional. The WHERE clause is built from the filters
# the user actually filled in; each condition is a fixed string written
# here, and every user value is passed through a ? placeholder.
# The SAME conditions are used for the trial list and the statistics,
# so the numbers always describe exactly the rows shown.
# ---------------------------------------------------------------------
REPORT_FROM = """
    FROM Trial t
    JOIN Cases  c  ON c.case_id   = t.case_id
    JOIN Person p  ON p.person_id = t.judge_id
    JOIN Court  co ON co.court_id = t.court_id
"""


def build_report_where(args):
    conditions, params = [], []

    def add(sql, value):
        conditions.append(sql)
        params.append(value)

    def get_int(name):
        value = args.get(name, "").strip()
        if not value:
            return None
        try:
            return int(value)
        except ValueError:
            raise ValueError(f"{name} must be a number")

    if args.get("date_from"):
        add("t.trial_date >= ?", args["date_from"])
    if args.get("date_to"):
        add("t.trial_date <= ?", args["date_to"])
    if (v := get_int("case_id")) is not None:
        add("t.case_id = ?", v)
    if args.get("case_type"):
        add("c.type = ?", args["case_type"])
    if (v := get_int("judge_id")) is not None:
        add("t.judge_id = ?", v)
    if (v := get_int("court_id")) is not None:
        add("t.court_id = ?", v)
    if args.get("outcome"):
        add("t.outcome = ?", args["outcome"])
    if (v := get_int("min_mins")) is not None:
        add("t.duration_mins >= ?", v)
    if (v := get_int("max_mins")) is not None:
        add("t.duration_mins <= ?", v)
    if args.get("desc", "").strip():
        add("t.description LIKE ?", f"%{args['desc'].strip()}%")
    if (v := get_int("person_id")) is not None:
        # People live in Members, not Trial: keep trials where that
        # person appears in any role.
        add("""EXISTS (SELECT 1 FROM Members m
                       WHERE m.trial_id = t.trial_id AND m.person_id = ?)""", v)

    where = (" WHERE " + " AND ".join(conditions)) if conditions else ""
    return where, params


@app.get("/api/report")
def report():
    try:
        where, params = build_report_where(request.args)
    except ValueError as e:
        return error(str(e))

    db = get_db()

    # All four queries run in ONE read transaction, so they read the same
    # snapshot: if another user saves a trial halfway through, the stats
    # still match the rows (no mix of before/after data).
    with transaction(db, "DEFERRED"):
        # 1) The matching trials.
        trials = db.execute(
            """SELECT t.trial_id, t.trial_date, t.start_time, t.duration_mins,
                      t.description, t.outcome,
                      c.name AS case_name, c.type AS case_type,
                      p.name AS judge_name, co.building AS court_name,
                      (SELECT COUNT(*) FROM Members m
                        WHERE m.trial_id = t.trial_id) AS member_count,
                      (SELECT COUNT(*) FROM Members m
                        WHERE m.trial_id = t.trial_id AND m.role = 'Witness') AS witness_count,
                      (SELECT COUNT(*) FROM Members m
                        WHERE m.trial_id = t.trial_id AND m.role = 'Juror') AS juror_count
            """ + REPORT_FROM + where + " ORDER BY t.trial_date, t.start_time",
            params,
        ).fetchall()

        # 2) Summary statistics over the same trials.
        stats = db.execute(
            """SELECT COUNT(*)                        AS trial_count,
                      COUNT(DISTINCT t.case_id)       AS case_count,
                      ROUND(AVG(t.duration_mins), 1)  AS avg_duration,
                      COALESCE(SUM(t.duration_mins), 0) AS total_minutes,
                      ROUND(AVG((SELECT COUNT(*) FROM Members m
                                  WHERE m.trial_id = t.trial_id)), 1) AS avg_participants,
                      ROUND(AVG((SELECT COUNT(*) FROM Members m
                                  WHERE m.trial_id = t.trial_id
                                    AND m.role = 'Witness')), 1)     AS avg_witnesses,
                      COALESCE(SUM(EXISTS (SELECT 1 FROM Members m
                                  WHERE m.trial_id = t.trial_id
                                    AND m.role = 'Juror')), 0)       AS jury_trials
            """ + REPORT_FROM + where,
            params,
        ).fetchone()

        # 3) How many trials ended in each outcome.
        outcomes = db.execute(
            "SELECT t.outcome, COUNT(*) AS count" + REPORT_FROM + where +
            " GROUP BY t.outcome ORDER BY count DESC, t.outcome",
            params,
        ).fetchall()

        # 4) Participants of the matching trials: join Members (and Person for
        #    the name) to Trial on trial_id, with the same filters applied.
        member_rows = db.execute(
            """SELECT m.trial_id, m.person_id, mp.name, m.role
               FROM Members m
               JOIN Person mp ON mp.person_id = m.person_id
               JOIN Trial  t  ON t.trial_id   = m.trial_id
               JOIN Cases  c  ON c.case_id    = t.case_id
               JOIN Person p  ON p.person_id  = t.judge_id
               JOIN Court  co ON co.court_id  = t.court_id
            """ + where + " ORDER BY m.trial_id, m.role, mp.name",
            params,
        ).fetchall()

    # Attach each trial's members to it: {trial_id: [members...]}.
    members_by_trial = {}
    for r in member_rows:
        members_by_trial.setdefault(r["trial_id"], []).append(
            {"person_id": r["person_id"], "name": r["name"], "role": r["role"]}
        )
    trial_list = rows_to_dicts(trials)
    for t in trial_list:
        t["members"] = members_by_trial.get(t["trial_id"], [])

    return jsonify(
        trials=trial_list,
        stats=dict(stats),
        outcomes=rows_to_dicts(outcomes),
    )


# ---------------------------------------------------------------------
# Frontend (deployment only): serve the built Angular app from backend/static
# so the whole site is one URL. /api/* routes above take precedence.
# ---------------------------------------------------------------------
@app.get("/", defaults={"path": ""})
@app.get("/<path:path>")
def frontend(path):
    if path.startswith("api/"):
        return error("Not found", 404)
    if path and os.path.isfile(os.path.join(STATIC_DIR, path)):
        return send_from_directory(STATIC_DIR, path)   # JS, CSS, favicon
    if os.path.isfile(os.path.join(STATIC_DIR, "index.html")):
        return send_from_directory(STATIC_DIR, "index.html")  # /trials, /report
    return "Frontend not built. In development, open http://localhost:4200.", 404


if __name__ == "__main__":
    app.run(port=5001, debug=True)
