-- =====================================================================
-- CS348 Project - Court Trials Database (SQLite)
--
-- Run:  sqlite3 court.db < schema.sql
--
-- NOTE: SQLite only enforces foreign keys when this PRAGMA is on, and it
-- is per-connection. The Flask app must also run it on every connection.
-- =====================================================================
PRAGMA foreign_keys = ON;

-- Drop in reverse dependency order so the script can be re-run.
DROP TABLE IF EXISTS Members;
DROP TABLE IF EXISTS Trial;
DROP TABLE IF EXISTS Judge;
DROP TABLE IF EXISTS Cases;
DROP TABLE IF EXISTS Court;
DROP TABLE IF EXISTS Person;

-- ---------------------------------------------------------------------
-- Person: everyone involved in any trial (judges, jurors, witnesses,
-- parties, attorneys). One row per real person, no matter how many
-- trials or roles they have.
-- ---------------------------------------------------------------------
CREATE TABLE Person (
    person_id  INTEGER PRIMARY KEY,
    name       TEXT    NOT NULL,
    phone      TEXT,
    email      TEXT    UNIQUE
);

-- ---------------------------------------------------------------------
-- Judge: subtype of Person. Lists which people can preside over a trial,
-- and feeds the judge drop-down in the UI.
--   ON DELETE CASCADE: deleting a person removes their Judge row...
--   ...but Trial.judge_id is RESTRICT, so a person who has presided
--   over a trial cannot be deleted at all.
-- ---------------------------------------------------------------------
CREATE TABLE Judge (
    person_id  INTEGER PRIMARY KEY
               REFERENCES Person(person_id) ON DELETE CASCADE
);

-- ---------------------------------------------------------------------
-- Court: courthouse buildings (lookup table / drop-down source).
-- ---------------------------------------------------------------------
CREATE TABLE Court (
    court_id   INTEGER PRIMARY KEY,
    building   TEXT    NOT NULL,
    address    TEXT    NOT NULL
);

-- ---------------------------------------------------------------------
-- Cases: a legal case. One case can have several trials/hearings
-- (arraignment -> trial -> sentencing). Named "Cases" because CASE is
-- an SQL keyword.
-- ---------------------------------------------------------------------
CREATE TABLE Cases (
    case_id    INTEGER PRIMARY KEY,
    name       TEXT    NOT NULL,
    type       TEXT    NOT NULL
               CHECK (type IN ('Criminal', 'Civil', 'Family', 'Traffic')),
    issue      TEXT,
    facts      TEXT
);

-- ---------------------------------------------------------------------
-- Trial: MAIN TABLE for Requirement 1 (add / edit / delete).
--   Dates/times are ISO-8601 TEXT ('YYYY-MM-DD', 'HH:MM') because SQLite
--   has no DATE type; ISO strings sort and compare correctly, so
--   BETWEEN works for the report's date-range filter.
--   FKs are RESTRICT: you cannot delete a case, court or judge that
--   still has trials.
-- ---------------------------------------------------------------------
CREATE TABLE Trial (
    trial_id       INTEGER PRIMARY KEY,
    case_id        INTEGER NOT NULL
                   REFERENCES Cases(case_id)    ON DELETE RESTRICT,
    judge_id       INTEGER NOT NULL
                   REFERENCES Judge(person_id)  ON DELETE RESTRICT,
    description    TEXT,
    trial_date     TEXT    NOT NULL
                   CHECK (trial_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    start_time     TEXT    NOT NULL
                   CHECK (start_time GLOB '[0-2][0-9]:[0-5][0-9]'),
    duration_mins  INTEGER NOT NULL CHECK (duration_mins > 0),
    court_id       INTEGER NOT NULL
                   REFERENCES Court(court_id)   ON DELETE RESTRICT,
    outcome        TEXT    NOT NULL DEFAULT 'Pending'
                   CHECK (outcome IN ('Pending', 'Guilty', 'Not Guilty',
                                      'Dismissed', 'Settled'))
);

-- ---------------------------------------------------------------------
-- Members: junction table, Trial <-> Person (many-to-many) with a role.
--   PK (trial_id, person_id): a person has exactly one role per trial.
--   trial_id  ON DELETE CASCADE : deleting a trial deletes its members.
--   person_id ON DELETE RESTRICT: can't delete a person who took part in
--                                 a trial (keeps the court record intact).
--   The judge is NOT stored here; it is Trial.judge_id.
-- ---------------------------------------------------------------------
CREATE TABLE Members (
    trial_id   INTEGER NOT NULL
               REFERENCES Trial(trial_id)   ON DELETE CASCADE,
    person_id  INTEGER NOT NULL
               REFERENCES Person(person_id) ON DELETE RESTRICT,
    role       TEXT    NOT NULL
               CHECK (role IN ('Juror', 'Witness', 'Defendant', 'Prosecutor',
                               'Defense Attorney', 'Plaintiff', 'Plaintiff Attorney')),
    PRIMARY KEY (trial_id, person_id)
);

-- =====================================================================
-- INDEXES
-- Primary keys and UNIQUE(email) already get an index automatically.
-- These support the frequent queries in backend/app.py. Check any of
-- them with:  EXPLAIN QUERY PLAN <query>;
-- =====================================================================

-- Report (Req 2): date-range filter  t.trial_date >= ? AND t.trial_date <= ?
-- and the ORDER BY t.trial_date, t.start_time used by the report and the
-- Trials page list. The index is already in that order, so no sort step.
CREATE INDEX idx_trial_date_time ON Trial(trial_date, start_time);

-- Report: filters  t.judge_id = ?,  t.court_id = ?,  t.case_id = ?
-- Also used by the ON DELETE RESTRICT checks: deleting a judge, court or
-- case must look up "does any Trial still reference it?".
CREATE INDEX idx_trial_judge ON Trial(judge_id);
CREATE INDEX idx_trial_court ON Trial(court_id);
CREATE INDEX idx_trial_case  ON Trial(case_id);

-- Report: case-type filter  c.type = ?
-- Lookups: SELECT DISTINCT type FROM Cases (the case-type drop-down).
CREATE INDEX idx_cases_type ON Cases(type);

-- Report: per-trial counts  WHERE m.trial_id = ? AND m.role = 'Witness'
-- (and 'Juror'). Both columns are in the index, so the count is answered
-- from the index alone (covering index).
CREATE INDEX idx_members_trial_role ON Members(trial_id, role);

-- Lookups: participants drop-down (Person JOIN Members ON person_id).
-- ON DELETE RESTRICT check when deleting a person (Members.person_id = ?).
-- The primary key (trial_id, person_id) can't help here: person_id is
-- its second column.
CREATE INDEX idx_members_person ON Members(person_id);

-- Not indexed on purpose:
--   Trial.outcome  - only 5 possible values, an index would barely narrow it.
--   Trial.description - searched with LIKE '%text%'; a leading % can't use
--                       a B-tree index.

-- =====================================================================
-- SAMPLE DATA (AI-Generated)
-- =====================================================================

INSERT INTO Person (person_id, name, phone, email) VALUES
 ( 1, 'Margaret Ellis',  '765-555-0101', 'mellis@court.gov'),
 ( 2, 'David Kim',       '765-555-0102', 'dkim@court.gov'),
 ( 3, 'Rosa Alvarez',    '765-555-0103', 'ralvarez@court.gov'),
 ( 4, 'Samuel Brooks',   '765-555-0104', 'sbrooks@court.gov'),
 ( 5, 'Laura Bennett',   '765-555-0105', 'lbennett@da.gov'),
 ( 6, 'Marcus Hill',     '765-555-0106', 'mhill@da.gov'),
 ( 7, 'Nina Shah',       '765-555-0107', 'nshah@shahlaw.com'),
 ( 8, 'Peter Wallace',   '765-555-0108', 'pwallace@wallacelegal.com'),
 ( 9, 'Grace Lin',       '765-555-0109', 'glin@linpartners.com'),
 (10, 'Omar Haddad',     '765-555-0110', 'ohaddad@haddadlaw.com'),
 (11, 'James Miller',    '765-555-0111', 'jmiller@example.com'),
 (12, 'Carlos Ortiz',    '765-555-0112', 'cortiz@example.com'),
 (13, 'Wei Chen',        '765-555-0113', 'wchen@example.com'),
 (14, 'Karen Doyle',     '765-555-0114', 'kdoyle@brightline.com'),
 (15, 'Anita Patel',     '765-555-0115', 'apatel@example.com'),
 (16, 'Raj Patel',       '765-555-0116', 'rpatel@example.com'),
 (17, 'Tom Nguyen',      '765-555-0117', 'tnguyen@example.com'),
 (18, 'Emily Harper',    '765-555-0118', 'eharper@example.com'),
 (19, 'Frank Russo',     '765-555-0119', 'frusso@lakesideapts.com'),
 (20, 'Dana Reyes',      '765-555-0120', 'dreyes@police.gov'),
 (21, 'Sarah Cole',      '765-555-0121', 'scole@example.com'),
 (22, 'Ben Turner',      '765-555-0122', 'bturner@example.com'),
 (23, 'Alice Moore',     '765-555-0123', 'amoore@example.com'),
 (24, 'Brian Scott',     '765-555-0124', 'bscott@example.com'),
 (25, 'Chloe Adams',     '765-555-0125', 'cadams@example.com'),
 (26, 'Derek Young',     '765-555-0126', 'dyoung@example.com'),
 (27, 'Elena Cruz',      '765-555-0127', 'ecruz@example.com'),
 (28, 'Felix Grant',     '765-555-0128', 'fgrant@example.com'),
 (29, 'Hannah Price',    '765-555-0129', 'hprice@example.com'),
 (30, 'Ivan Petrov',     '765-555-0130', 'ipetrov@example.com'),
 (31, 'Gina Lopez',      '765-555-0131', 'glopez@example.com'),
 (32, 'Henry Walsh',     '765-555-0132', 'hwalsh@example.com'),
 (33, 'Iris Kang',       '765-555-0133', 'ikang@example.com'),
 (34, 'Rachel Foster',   '765-555-0134', 'rfoster@fosterlaw.com'),
 (35, 'Victor Mendes',   '765-555-0135', 'vmendes@mendesfamilylaw.com');

INSERT INTO Judge (person_id) VALUES (1), (2), (3), (4);

INSERT INTO Court (court_id, building, address) VALUES
 (1, 'Tippecanoe County Courthouse', '301 Main St, Lafayette, IN'),
 (2, 'Superior Court Annex',         '20 N 3rd St, Lafayette, IN'),
 (3, 'Municipal Traffic Court',      '450 Ferry St, Lafayette, IN');

INSERT INTO Cases (case_id, name, type, issue, facts) VALUES
 (1, 'State v. Miller',               'Criminal', 'Burglary',
     'Defendant allegedly entered a closed hardware store at night.'),
 (2, 'State v. Ortiz',                'Criminal', 'Driving under the influence',
     'Defendant stopped at a checkpoint with BAC reported at 0.09.'),
 (3, 'Chen v. Brightline Corp',       'Civil',    'Breach of contract',
     'Plaintiff claims unpaid invoices for software services.'),
 (4, 'In re Patel Custody',           'Family',   'Child custody',
     'Parents dispute primary physical custody of two children.'),
 (5, 'State v. Nguyen',               'Traffic',  'Reckless driving',
     'Defendant cited for 30 mph over the limit in a school zone.'),
 (6, 'Harper v. Lakeside Apartments', 'Civil',    'Negligence',
     'Plaintiff injured on an unlit stairway at the apartment complex.');

INSERT INTO Trial (trial_id, case_id, judge_id, description, trial_date,
                   start_time, duration_mins, court_id, outcome) VALUES
 ( 1, 2, 2, 'Pretrial motion hearing', '2026-09-30', '15:00',  45, 2, 'Pending'),
 ( 2, 1, 1, 'Arraignment',             '2026-10-05', '09:00',  30, 1, 'Pending'),
 ( 3, 2, 2, 'Bench trial',             '2026-10-14', '13:00', 120, 2, 'Not Guilty'),
 ( 4, 3, 3, 'Settlement hearing',      '2026-10-21', '10:00',  90, 1, 'Settled'),
 ( 5, 4, 4, 'Custody hearing',         '2026-10-28', '14:00', 150, 2, 'Pending'),
 ( 6, 1, 1, 'Jury trial',              '2026-11-02', '09:30', 360, 1, 'Guilty'),
 ( 7, 5, 2, 'Traffic hearing',         '2026-11-04', '08:30',  20, 3, 'Dismissed'),
 ( 8, 6, 3, 'Jury trial',              '2026-11-16', '09:00', 300, 1, 'Pending'),
 ( 9, 1, 1, 'Sentencing',              '2026-11-30', '10:00',  60, 1, 'Pending'),
 (10, 4, 4, 'Follow-up custody review','2026-12-07', '11:00',  60, 2, 'Pending');

INSERT INTO Members (trial_id, person_id, role) VALUES
 -- 1: State v. Ortiz, pretrial
 (1, 12, 'Defendant'), (1, 6, 'Prosecutor'), (1, 8, 'Defense Attorney'),
 -- 2: State v. Miller, arraignment
 (2, 11, 'Defendant'), (2, 5, 'Prosecutor'), (2, 7, 'Defense Attorney'),
 -- 3: State v. Ortiz, bench trial
 (3, 12, 'Defendant'), (3, 6, 'Prosecutor'), (3, 8, 'Defense Attorney'),
 (3, 20, 'Witness'),
 -- 4: Chen v. Brightline
 (4, 13, 'Plaintiff'), (4, 14, 'Defendant'), (4, 9, 'Defense Attorney'),
 (4, 22, 'Witness'), (4, 34, 'Plaintiff Attorney'),
 -- 5: Patel custody
 (5, 15, 'Plaintiff'), (5, 16, 'Defendant'), (5, 10, 'Defense Attorney'),
 (5, 29, 'Witness'), (5, 35, 'Plaintiff Attorney'),
 -- 6: State v. Miller, jury trial
 (6, 11, 'Defendant'), (6, 5, 'Prosecutor'), (6, 7, 'Defense Attorney'),
 (6, 20, 'Witness'), (6, 21, 'Witness'),
 (6, 23, 'Juror'), (6, 24, 'Juror'), (6, 25, 'Juror'),
 (6, 26, 'Juror'), (6, 27, 'Juror'), (6, 28, 'Juror'),
 -- 7: State v. Nguyen, traffic
 (7, 17, 'Defendant'), (7, 6, 'Prosecutor'), (7, 20, 'Witness'),
 -- 8: Harper v. Lakeside, jury trial
 (8, 18, 'Plaintiff'), (8, 19, 'Defendant'), (8, 9, 'Defense Attorney'),
 (8, 22, 'Witness'), (8, 29, 'Witness'), (8, 30, 'Witness'),
 (8, 34, 'Plaintiff Attorney'),
 (8, 26, 'Juror'), (8, 27, 'Juror'), (8, 28, 'Juror'),
 (8, 31, 'Juror'), (8, 32, 'Juror'), (8, 33, 'Juror'),
 -- 9: State v. Miller, sentencing
 (9, 11, 'Defendant'), (9, 5, 'Prosecutor'), (9, 7, 'Defense Attorney'),
 -- 10: Patel custody follow-up
 (10, 15, 'Plaintiff'), (10, 16, 'Defendant'), (10, 10, 'Defense Attorney'),
 (10, 35, 'Plaintiff Attorney');
