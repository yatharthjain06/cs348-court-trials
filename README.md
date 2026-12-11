# CS348 Project – Court Trials Database

A database-backed web app for tracking court cases, the trials and hearings held for each case, and everyone who took part in each trial (defendants, attorneys, witnesses, jurors…).

- **Requirement 1:** add, edit and delete trials, including their participants (**Trials** page).
- **Requirement 2:** a filterable report with statistics (**Report** page).

## Tech stack

| Layer | Technology | Folder |
|---|---|---|
| Frontend | Angular 22 (TypeScript) | `cs348-app/` |
| Backend | Python 3, Flask, flask-cors | `backend/app.py` |
| Database | SQLite | `backend/schema.sql` → `backend/court.db` |

The Angular app calls a small JSON API (`/api/...`) served by Flask. All SQL lives in `backend/app.py` (queries) and `backend/schema.sql` (tables, indexes, sample data).

## Running it locally

```bash
# 1. Database (re-run any time to reset to the sample data)
cd backend
sqlite3 court.db < schema.sql

# 2. Backend: http://localhost:5001
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
python app.py

# 3. Frontend: http://localhost:4200   (separate terminal, Node 22.22+ or 24+)
cd cs348-app
npm install
npm start
```

## Database design

| Table | Columns | Keys and constraints |
|---|---|---|
| `Person` | person_id, name, phone, email | PK(person_id); name NOT NULL; email UNIQUE |
| `Judge` | person_id | PK(person_id); FK → Person (ON DELETE CASCADE) |
| `Court` | court_id, building, address | PK(court_id) |
| `Cases` | case_id, name, type, issue, facts | PK(case_id); type IN (Criminal, Civil, Family, Traffic) |
| `Trial` | trial_id, case_id, judge_id, description, trial_date, start_time, duration_mins, court_id, outcome | PK(trial_id); FKs → Cases, Judge, Court (ON DELETE RESTRICT); outcome IN (…) DEFAULT 'Pending' |
| `Members` | trial_id, person_id, role | PK(trial_id, person_id); FK → Trial (CASCADE), FK → Person (RESTRICT); role IN (…) |

`Trial` is the main table for Requirement 1. `Members` is the junction table between Trial and Person, with a role. See `backend/schema.sql` for comments on each design choice.

## SQL injection protection

Every query in `backend/app.py` is a **parameterized query (prepared statement)**. The SQL text contains `?` placeholders, and user values are passed separately, for example:

```python
db.execute("DELETE FROM Trial WHERE trial_id = ?", (trial_id,))
```

SQLite compiles the SQL first and then binds the values as data, so input like `' OR 1=1 --` is compared as a plain string and is never run as SQL.

**The report is the one place where the SQL text is built in code** (`build_report_where()`). It only ever joins **fixed condition strings written in the code** (e.g. `"t.judge_id = ?"`), chosen by which filters are filled in. Every user value still goes through a `?`. A test search for `' OR 1=1 --` in the description filter returns 0 rows.

**Extra input checks:**
- ids and minutes must be integers;
- `transaction()` only accepts the fixed strings `DEFERRED` or `IMMEDIATE`;
- roles, outcomes and case types are also enforced by `CHECK` constraints in the database.

## Indexes

Primary keys and `UNIQUE(email)` are indexed automatically. These extra indexes are defined in `backend/schema.sql`. All plans below were checked with `EXPLAIN QUERY PLAN`.

| Index | Queries it supports | Without → with the index |
|---|---|---|
| `idx_trial_date_time` on Trial(trial_date, start_time) | **Report:** date-range filter `trial_date >= ? AND trial_date <= ?` and `ORDER BY trial_date, start_time`. **Trials page:** list ordered by date. | Full scan + temp B-tree sort → index range search, already in order |
| `idx_trial_judge` on Trial(judge_id) | **Report:** judge filter. ON DELETE RESTRICT check when a judge is deleted. | Full scan → index search |
| `idx_trial_court` on Trial(court_id) | **Report:** court filter. RESTRICT check when a court is deleted. | Full scan → index search |
| `idx_trial_case` on Trial(case_id) | **Report:** case filter, and the Cases → Trial join for the case-type filter. RESTRICT check when a case is deleted. | Full scan → index search |
| `idx_cases_type` on Cases(type) | **Report:** case-type filter. **Lookups:** `SELECT DISTINCT type` for the case-type drop-down. | Scan + temp B-tree → covering index |
| `idx_members_trial_role` on Members(trial_id, role) | **Report:** per-trial witness and juror counts (`trial_id = ? AND role = 'Witness'`). | PK search + row reads → covering index only |
| `idx_members_person` on Members(person_id) | **Lookups:** the report's "person involved" drop-down (Person JOIN Members). RESTRICT check when a person is deleted. | Full index scan → index search |

**Not indexed, on purpose:**
- `Trial.outcome`: only 5 values, so an index barely narrows the search.
- `Trial.description`: searched with `LIKE '%text%'`, and a leading `%` can't use a B-tree index.
- `Person.name`: only used to sort small drop-down lists.

## Transactions, concurrency and isolation level

**Transactions are explicit.** The connection is opened with `isolation_level=None`, so Python's `sqlite3` module never opens transactions on its own. Each request that needs one uses the `transaction()` helper in `app.py`: `BEGIN …`, then `COMMIT` if the block finishes, or `ROLLBACK` if it raises.

| Operation | Transaction | Why |
|---|---|---|
| Create, update or delete a trial | `BEGIN IMMEDIATE` | The `Trial` row and its `Members` rows change together: all or nothing. A trial with an invalid participant role is rolled back completely. `IMMEDIATE` takes the write lock at the start, so two users saving at the same moment are queued. With `DEFERRED`, both could read first, and one would then fail when upgrading to a write lock. |
| Report (4 queries) | `BEGIN DEFERRED` (read-only) | All four queries (rows, statistics, outcome counts, participants) read **the same snapshot**. If another user saves halfway through, the statistics still match the rows shown. |
| Lookups / single reads | autocommit | A single statement is already atomic. |

**Isolation level.** SQLite runs transactions at **SERIALIZABLE** isolation: only one write transaction can run at a time. With **WAL mode** (`PRAGMA journal_mode = WAL`):
- readers see a consistent snapshot as of their first read;
- readers never block the writer, and the writer never blocks readers, so reports keep working while someone saves;
- `timeout=5` makes a second writer wait up to 5 s for the lock. If it still can't get it, the API returns **503 "The database is busy, please try again."**

I kept SERIALIZABLE (SQLite's only level). Weaker levels would allow problems like a report whose statistics don't match its rows (non-repeatable reads), and writes in this app are short, so serializing them costs little.

**Demo:** `python backend/concurrency_demo.py` runs three experiments on a temporary copy of the database: snapshot reads, two writers taking turns (and timing out), and rollback of a half-finished trial.

**Known limitation (lost update):** if two users open the edit form for the *same* trial, the one who saves last overwrites the other's changes ("last writer wins"). Each save is atomic, but the form was read in an earlier request, so isolation levels alone can't prevent this. The fix would be **optimistic concurrency control**: add a `version` column, send it with the edit, and only `UPDATE … WHERE trial_id = ? AND version = ?`. If 0 rows are updated, tell the user someone else changed the trial.

## AI Usage

**Tool used:** Claude (Anthropic), through the Claude app, linked to my project folder.

**What AI assisted with:**
- **Database design review:** I designed the tables myself (Person, Trial, Members, Cases, Court, then a Judge subtype) over several drafts. Claude reviewed each draft and pointed out problems and helped me made changed to the schema design. I revised the design myself.
- **SQL:** I wrote `schema.sql` from my final design. However, Claude made a lot of refactors with comments to make a cleaner structure. Furthermore, Claude fully generated the sample data at the bottom. I proposed the indexes myself and Claude and Claude also suggested some changes and checked them with `EXPLAIN QUERY PLAN`.
- **Backend and frontend code:** I had some ideas for the endpoints in the Flask API in `app.py` (CRUD endpoints, lookups, report query builder, transaction helper). Claude refactored and generated a lot of the code to make the application more robust. Claudy fully generated the frontent for the Angular Trials and Report pages.
- **Documentation:** Claude built the comments and refactored a good bit of code. Other than this part, it also wrote the README.md

**How I verified and modified the output:**
- Wrote and revised the schema design myself, and added the `Plaintiff Attorney` role to the `CHECK` constraint myself.
- Ran the backend and frontend locally and checked that the trials load from the database.
- Caught a build error after an AI change (the template called functions missing from the component) and had it fixed.
- Asked follow-up questions until I understood the code I present: how the report's WHERE clause is built, why the participants query is separate, where each query lives, and which frontend files matter.

<!-- EDIT BEFORE SUBMITTING: keep only the lines below that you actually did, and add your own. -->
- Tested add, edit and delete in the browser, and checked that the report changes after an edit (shown in my Stage 2 demo).
- Rebuilt the database from `schema.sql` and tested constraints in the `sqlite3` shell (bad role, bad outcome, non-judge as judge, cascading delete).
- Ran `EXPLAIN QUERY PLAN` myself to confirm the indexes are used.
- Ran `concurrency_demo.py` and compared the behavior with the SQLite documentation on transactions and WAL (links below).

**References used to verify:**
- SQLite transactions: https://www.sqlite.org/lang_transaction.html
- SQLite isolation and WAL: https://www.sqlite.org/isolation.html, https://www.sqlite.org/wal.html
- `EXPLAIN QUERY PLAN`: https://www.sqlite.org/eqp.html
- Python `sqlite3` (placeholders, `isolation_level`): https://docs.python.org/3/library/sqlite3.html
- Flask: https://flask.palletsprojects.com/

## Known limitations
- Lost update on concurrent edits of the same trial (see above).
- Roles and outcomes are fixed by `CHECK` constraints instead of lookup tables.
- No login: the app assumes a single trusted user group.
- Nothing stops a trial's judge from also being listed as a participant in the same trial.
