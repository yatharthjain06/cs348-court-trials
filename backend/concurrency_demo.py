"""
Concurrency demo for the Stage 3 video.

Runs three small experiments with two separate connections ("user A" and
"user B") on a TEMPORARY COPY of court.db, so your real data is untouched.

    python concurrency_demo.py

1. Snapshot reads  - why the report runs its queries in one read transaction.
2. Two writers     - why writes use BEGIN IMMEDIATE + a busy timeout.
3. Atomicity       - a trial with a bad participant is rolled back completely.
"""
import os
import shutil
import sqlite3
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
tmpdir = tempfile.mkdtemp()
DB = os.path.join(tmpdir, "court_demo.db")
src = sqlite3.connect(os.path.join(HERE, "court.db"))
dst = sqlite3.connect(DB)
src.backup(dst)                 # safe copy, even if the app is running
src.close()
dst.close()


def connect(timeout=5):
    # Same settings as get_db() in app.py.
    c = sqlite3.connect(DB, isolation_level=None, timeout=timeout,
                        check_same_thread=False)
    c.execute("PRAGMA foreign_keys = ON")
    c.execute("PRAGMA journal_mode = WAL")
    return c


def pending(c):
    return c.execute("SELECT COUNT(*) FROM Trial WHERE outcome = 'Pending'").fetchone()[0]


T0 = time.time()


def log(who, msg):
    print(f"  [{time.time() - T0:4.1f}s] {who}: {msg}")


# ---------------------------------------------------------------------
print("\n1) SNAPSHOT READS (report = one DEFERRED read transaction)")
a, b = connect(), connect()
a.execute("BEGIN DEFERRED")
log("A", f"starts report, sees {pending(a)} pending trials")
b.execute("BEGIN IMMEDIATE")
b.execute("UPDATE Trial SET outcome = 'Dismissed' WHERE trial_id = 2")
b.execute("COMMIT")
log("B", "changed trial 2 to Dismissed and COMMITTED")
log("A", f"still inside its report, sees {pending(a)} pending  <- same snapshot")
a.execute("COMMIT")
log("A", f"next report (new transaction) sees {pending(a)} pending")
a.close(); b.close()

# ---------------------------------------------------------------------
print("\n2) TWO WRITERS (BEGIN IMMEDIATE + busy timeout = they take turns)")
T0 = time.time()
a, b = connect(), connect()


def user_a():
    a.execute("BEGIN IMMEDIATE")
    log("A", "BEGIN IMMEDIATE -> got the write lock, editing trial 3 ...")
    a.execute("UPDATE Trial SET duration_mins = 130 WHERE trial_id = 3")
    time.sleep(2)                       # A is slow to finish its save
    a.execute("COMMIT")
    log("A", "COMMIT -> releases the lock")


t = threading.Thread(target=user_a)
t.start()
time.sleep(0.3)
log("B", "BEGIN IMMEDIATE -> lock is taken, waiting (timeout = 5 s) ...")
b.execute("BEGIN IMMEDIATE")            # blocks until A commits
log("B", "got the write lock after A finished")
b.execute("UPDATE Trial SET duration_mins = 140 WHERE trial_id = 3")
b.execute("COMMIT")
t.join()
log("result", f"trial 3 duration = "
              f"{b.execute('SELECT duration_mins FROM Trial WHERE trial_id = 3').fetchone()[0]}"
              " (B saved last: last writer wins)")

print("   Same thing with a 1 s timeout: B gives up instead of waiting forever")
T0 = time.time()
a2, b2 = connect(), connect(timeout=1)
a2.execute("BEGIN IMMEDIATE")
log("A", "holds the write lock")
try:
    b2.execute("BEGIN IMMEDIATE")
except sqlite3.OperationalError as e:
    log("B", f"error after waiting: {e!r} -> the app would return an error")
a2.execute("ROLLBACK")
for c in (a, b, a2, b2):
    c.close()

# ---------------------------------------------------------------------
print("\n3) ATOMICITY (trial + its participants in one transaction)")
T0 = time.time()
c = connect()
before = c.execute("SELECT COUNT(*) FROM Trial").fetchone()[0]
try:
    c.execute("BEGIN IMMEDIATE")
    cur = c.execute("""INSERT INTO Trial (case_id, judge_id, court_id, trial_date,
                                          start_time, duration_mins)
                       VALUES (2, 2, 2, '2026-12-20', '09:00', 60)""")
    log("app", f"inserted trial {cur.lastrowid}")
    c.execute("INSERT INTO Members VALUES (?, 12, 'Defendant')", (cur.lastrowid,))
    log("app", "inserted a Defendant")
    c.execute("INSERT INTO Members VALUES (?, 6, 'Judge')", (cur.lastrowid,))
    c.execute("COMMIT")
except sqlite3.IntegrityError as e:
    c.execute("ROLLBACK")
    log("app", f"bad role rejected ({e}) -> ROLLBACK")
after = c.execute("SELECT COUNT(*) FROM Trial").fetchone()[0]
log("result", f"trials before = {before}, after = {after}  <- nothing half-saved")
c.close()

shutil.rmtree(tmpdir, ignore_errors=True)
print()
