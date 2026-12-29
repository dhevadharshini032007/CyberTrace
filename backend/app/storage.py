import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator
from uuid import uuid4

DB_PATH = Path(os.getenv("CYBERTRACE_DB", Path(__file__).resolve().parents[1] / "data" / "cybertrace.sqlite3"))
SCHEMA_VERSION = 2


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    try:
        with db:
            yield db
    finally:
        db.close()


def _create_initial_schema(db: sqlite3.Connection) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS uploads (
        id TEXT PRIMARY KEY, filename TEXT NOT NULL, category TEXT NOT NULL,
        uploaded_at TEXT NOT NULL, original_content BLOB NOT NULL, content_type TEXT,
        record_count INTEGER NOT NULL, normalized_count INTEGER NOT NULL,
        invalid_count INTEGER NOT NULL, status TEXT NOT NULL
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS records (
        upload_id TEXT NOT NULL REFERENCES uploads(id) ON DELETE CASCADE,
        row_number INTEGER NOT NULL, normalized_json TEXT, raw_json TEXT NOT NULL,
        issue TEXT, PRIMARY KEY(upload_id, row_number)
    )""")
    required_columns = {
        "uploads": {"id", "filename", "category", "uploaded_at", "original_content", "content_type", "record_count", "normalized_count", "invalid_count", "status"},
        "records": {"upload_id", "row_number", "normalized_json", "raw_json", "issue"},
    }
    for table, expected in required_columns.items():
        actual = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
        if not expected.issubset(actual):
            missing = ", ".join(sorted(expected - actual))
            raise RuntimeError(f"Cannot migrate CyberTrace database: {table} is missing column(s): {missing}")
    violations = db.execute("PRAGMA foreign_key_check").fetchall()
    if violations:
        raise RuntimeError(f"Cannot migrate CyberTrace database: found {len(violations)} orphaned record row(s)")


def _create_correlation_schema(db: sqlite3.Connection) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS correlation_runs (
        id TEXT PRIMARY KEY,
        fingerprint TEXT NOT NULL UNIQUE,
        window_seconds INTEGER NOT NULL CHECK(window_seconds > 0),
        algorithm_version TEXT NOT NULL,
        created_at TEXT NOT NULL
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS correlation_groups (
        id TEXT PRIMARY KEY,
        run_id TEXT NOT NULL REFERENCES correlation_runs(id) ON DELETE CASCADE,
        group_number INTEGER NOT NULL,
        event_count INTEGER NOT NULL CHECK(event_count >= 2),
        UNIQUE(run_id, group_number)
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS correlation_group_events (
        group_id TEXT NOT NULL REFERENCES correlation_groups(id) ON DELETE CASCADE,
        upload_id TEXT NOT NULL,
        row_number INTEGER NOT NULL,
        connection_type TEXT NOT NULL CHECK(connection_type IN ('anchor', 'direct', 'indirect')),
        relationship_depth INTEGER NOT NULL CHECK(relationship_depth >= 0),
        via_upload_id TEXT,
        via_row_number INTEGER,
        reasons_json TEXT NOT NULL,
        time_delta_seconds REAL,
        PRIMARY KEY(group_id, upload_id, row_number),
        FOREIGN KEY(upload_id, row_number) REFERENCES records(upload_id, row_number) ON DELETE CASCADE,
        FOREIGN KEY(group_id, via_upload_id, via_row_number)
            REFERENCES correlation_group_events(group_id, upload_id, row_number)
            DEFERRABLE INITIALLY DEFERRED
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS correlation_relationships (
        group_id TEXT NOT NULL REFERENCES correlation_groups(id) ON DELETE CASCADE,
        left_upload_id TEXT NOT NULL,
        left_row_number INTEGER NOT NULL,
        right_upload_id TEXT NOT NULL,
        right_row_number INTEGER NOT NULL,
        matched_identifiers_json TEXT NOT NULL,
        time_delta_seconds REAL NOT NULL,
        PRIMARY KEY(group_id, left_upload_id, left_row_number, right_upload_id, right_row_number),
        FOREIGN KEY(group_id, left_upload_id, left_row_number)
            REFERENCES correlation_group_events(group_id, upload_id, row_number) ON DELETE CASCADE,
        FOREIGN KEY(group_id, right_upload_id, right_row_number)
            REFERENCES correlation_group_events(group_id, upload_id, row_number) ON DELETE CASCADE
    )""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_correlation_groups_run ON correlation_groups(run_id, group_number)")
    db.execute("CREATE INDEX IF NOT EXISTS idx_correlation_group_events_record ON correlation_group_events(upload_id, row_number)")
    violations = db.execute("PRAGMA foreign_key_check").fetchall()
    if violations:
        raise RuntimeError(f"Cannot migrate CyberTrace database: correlation schema has {len(violations)} foreign-key violation(s)")


MIGRATIONS = {1: _create_initial_schema, 2: _create_correlation_schema}


def initialize_database() -> None:
    with connect() as db:
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            raise RuntimeError(f"Database schema version {version} is newer than this CyberTrace version supports ({SCHEMA_VERSION}).")
        while version < SCHEMA_VERSION:
            next_version = version + 1
            migration = MIGRATIONS.get(next_version)
            if migration is None:
                raise RuntimeError(f"Missing CyberTrace database migration for version {next_version}.")
            db.execute("BEGIN IMMEDIATE")
            try:
                migration(db)
                db.execute(f"PRAGMA user_version = {next_version}")
                db.commit()
            except Exception:
                db.rollback()
                raise
            version = next_version


def save_upload(summary: dict, content: bytes, content_type: str | None, rows: list[dict]) -> None:
    with connect() as db:
        db.execute("""INSERT INTO uploads VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", (
            summary["id"], summary["filename"], summary["category"], summary["uploaded_at"],
            content, content_type, summary["record_count"], summary["normalized_count"],
            summary["invalid_count"], summary["status"],
        ))
        db.executemany("INSERT INTO records VALUES (?, ?, ?, ?, ?)", [
            (summary["id"], row["row_number"], json.dumps(row.get("normalized"), ensure_ascii=False),
             json.dumps(row["raw"], ensure_ascii=False), row.get("issue")) for row in rows
        ])


def list_uploads() -> list[dict]:
    with connect() as db:
        return [dict(row) for row in db.execute("SELECT id, filename, category, record_count, normalized_count, invalid_count, status, uploaded_at FROM uploads ORDER BY uploaded_at DESC")]


def get_dashboard_summary() -> dict:
    with connect() as db:
        row = db.execute("""SELECT COUNT(*) AS evidence_files,
            COALESCE(SUM(normalized_count), 0) AS normalized_records,
            COALESCE(SUM(invalid_count), 0) AS invalid_records,
            MAX(uploaded_at) AS latest_uploaded_at
            FROM uploads""").fetchone()
        return dict(row)


def get_correlation_events() -> list[dict]:
    with connect() as db:
        rows = db.execute("""SELECT r.upload_id, r.row_number, r.normalized_json,
            u.filename, u.category
            FROM records AS r JOIN uploads AS u ON u.id = r.upload_id
            WHERE r.issue IS NULL AND r.normalized_json IS NOT NULL
            ORDER BY r.upload_id, r.row_number""").fetchall()
        return [{"upload_id": row["upload_id"], "row_number": row["row_number"],
                 "filename": row["filename"], "category": row["category"],
                 "event": json.loads(row["normalized_json"])} for row in rows]


def save_correlation_run(fingerprint: str, window_seconds: int, algorithm_version: str, groups: list[dict]) -> tuple[dict, bool]:
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        existing = db.execute("SELECT id FROM correlation_runs WHERE fingerprint = ?", (fingerprint,)).fetchone()
        if existing:
            run = get_correlation_run(existing["id"], db=db)
            return run, True

        run_id = str(uuid4())
        created_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        db.execute("INSERT INTO correlation_runs VALUES (?, ?, ?, ?, ?)",
                   (run_id, fingerprint, window_seconds, algorithm_version, created_at))
        for group_number, group in enumerate(groups, start=1):
            group_id = str(uuid4())
            db.execute("INSERT INTO correlation_groups VALUES (?, ?, ?, ?)",
                       (group_id, run_id, group_number, len(group["events"])))
            for member in group["events"]:
                db.execute("""INSERT INTO correlation_group_events
                    (group_id, upload_id, row_number, connection_type, relationship_depth,
                     via_upload_id, via_row_number, reasons_json, time_delta_seconds)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""", (
                    group_id, member["upload_id"], member["row_number"], member["connection_type"],
                    member["relationship_depth"], member.get("via_upload_id"), member.get("via_row_number"),
                    json.dumps(member["reasons"], ensure_ascii=False), member.get("time_delta_seconds"),
                ))
            db.executemany("""INSERT INTO correlation_relationships
                (group_id, left_upload_id, left_row_number, right_upload_id, right_row_number,
                 matched_identifiers_json, time_delta_seconds) VALUES (?, ?, ?, ?, ?, ?, ?)""", [
                (group_id, relation["left_upload_id"], relation["left_row_number"],
                 relation["right_upload_id"], relation["right_row_number"],
                 json.dumps(relation["matched_identifiers"], ensure_ascii=False), relation["time_delta_seconds"])
                for relation in group["relationships"]
            ])
        return get_correlation_run(run_id, db=db), False


def get_correlation_run(run_id: str | None = None, db: sqlite3.Connection | None = None) -> dict | None:
    if db is not None:
        if run_id is None:
            row = db.execute("""SELECT id, fingerprint, window_seconds, algorithm_version, created_at
                FROM correlation_runs ORDER BY created_at DESC, id DESC LIMIT 1""").fetchone()
        else:
            row = db.execute("SELECT id, fingerprint, window_seconds, algorithm_version, created_at FROM correlation_runs WHERE id = ?", (run_id,)).fetchone()
        if row is None:
            return None
        result = dict(row)
        totals = db.execute("""SELECT COUNT(*) AS group_count, COALESCE(SUM(event_count), 0) AS related_event_count
            FROM correlation_groups WHERE run_id = ?""", (result["id"],)).fetchone()
        result.update(dict(totals))
        return result
    with connect() as connection:
        return get_correlation_run(run_id, db=connection)


def get_correlation_groups(run_id: str) -> list[dict]:
    with connect() as db:
        return [dict(row) for row in db.execute("""SELECT id, group_number, event_count
            FROM correlation_groups WHERE run_id = ? ORDER BY group_number""", (run_id,))]


def get_correlation_group(group_id: str) -> dict | None:
    with connect() as db:
        row = db.execute("""SELECT g.id, g.run_id, g.group_number, g.event_count, r.window_seconds
            FROM correlation_groups AS g JOIN correlation_runs AS r ON r.id = g.run_id WHERE g.id = ?""", (group_id,)).fetchone()
        return dict(row) if row else None


def get_correlation_group_events(group_id: str) -> list[dict]:
    with connect() as db:
        rows = db.execute("""SELECT ge.*, u.filename, u.category, r.normalized_json
            FROM correlation_group_events AS ge
            JOIN records AS r ON r.upload_id = ge.upload_id AND r.row_number = ge.row_number
            JOIN uploads AS u ON u.id = ge.upload_id
            WHERE ge.group_id = ?
            ORDER BY ge.relationship_depth, ge.upload_id, ge.row_number""", (group_id,)).fetchall()
        return [{"upload_id": row["upload_id"], "row_number": row["row_number"],
                 "filename": row["filename"], "category": row["category"],
                 "connection_type": row["connection_type"], "relationship_depth": row["relationship_depth"],
                 "connected_via": ({"upload_id": row["via_upload_id"], "row_number": row["via_row_number"]}
                                   if row["via_upload_id"] is not None else None),
                 "reasons": json.loads(row["reasons_json"]), "time_delta_seconds": row["time_delta_seconds"],
                 "event": json.loads(row["normalized_json"])} for row in rows]


def get_correlation_group_relationships(group_id: str) -> list[dict]:
    with connect() as db:
        rows = db.execute("""SELECT left_upload_id, left_row_number, right_upload_id, right_row_number,
            matched_identifiers_json, time_delta_seconds FROM correlation_relationships
            WHERE group_id = ? ORDER BY left_upload_id, left_row_number, right_upload_id, right_row_number""", (group_id,)).fetchall()
        return [{"left": {"upload_id": row["left_upload_id"], "row_number": row["left_row_number"]},
                 "right": {"upload_id": row["right_upload_id"], "row_number": row["right_row_number"]},
                 "matched_identifiers": json.loads(row["matched_identifiers_json"]),
                 "time_delta_seconds": row["time_delta_seconds"]} for row in rows]


def get_upload(upload_id: str) -> dict | None:
    with connect() as db:
        row = db.execute("SELECT id, filename, category, record_count, normalized_count, invalid_count, status, uploaded_at FROM uploads WHERE id = ?", (upload_id,)).fetchone()
        return dict(row) if row else None


def get_records(upload_id: str, include_invalid: bool = False) -> list[dict]:
    with connect() as db:
        sql = "SELECT row_number, normalized_json, raw_json, issue FROM records WHERE upload_id = ? ORDER BY row_number"
        rows = db.execute(sql, (upload_id,)).fetchall()
        result = []
        for row in rows:
            if row["issue"] and not include_invalid:
                continue
            result.append({"row_number": row["row_number"], "normalized": json.loads(row["normalized_json"]) if row["normalized_json"] else None,
                           "raw_evidence": json.loads(row["raw_json"]), "issue": row["issue"]})
        return result


def get_original(upload_id: str) -> tuple[dict, bytes] | None:
    with connect() as db:
        row = db.execute("SELECT id, filename, content_type, original_content FROM uploads WHERE id = ?", (upload_id,)).fetchone()
        return (dict(row), row["original_content"]) if row else None
