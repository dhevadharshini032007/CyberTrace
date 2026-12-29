import json
import sqlite3
import unittest
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from app import storage
from app.main import app


SAMPLE_DATA = Path(__file__).resolve().parents[2] / "sample_data"


class CorrelationApiTests(unittest.TestCase):
    def setUp(self):
        self.original_db_path = storage.DB_PATH
        self.test_db = Path(__file__).resolve().parents[1] / "data" / f"test-correlation-{uuid4().hex}.sqlite3"
        storage.DB_PATH = self.test_db

    def tearDown(self):
        storage.DB_PATH = self.original_db_path
        for suffix in ("", "-wal", "-shm"):
            path = Path(str(self.test_db) + suffix)
            if path.exists():
                path.unlink()

    def upload_bytes(self, client: TestClient, filename: str, category: str, content: bytes):
        response = client.post("/api/uploads", data={"category": category},
                               files={"file": (filename, content)})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_samples_idempotency_and_restart_persistence(self):
        fixtures = [
            ("login-logs.csv", "login"),
            ("file-activity-logs.json", "file_activity"),
            ("process-logs.csv", "process"),
            ("network-logs.json", "network"),
            ("invalid-login-records.csv", "login"),
            ("invalid-network-records.json", "network"),
        ]
        with TestClient(app) as client:
            uploaded = []
            for filename, category in fixtures:
                evidence = (SAMPLE_DATA / filename).read_bytes()
                item = self.upload_bytes(client, filename, category, evidence)
                uploaded.append((item, evidence))
                self.assertEqual(client.get(f"/api/uploads/{item['id']}/original").content, evidence)

            summary = client.get("/api/dashboard/summary").json()
            self.assertEqual((summary["evidence_files"], summary["normalized_records"], summary["invalid_records"]), (6, 17, 4))
            first_run = client.post("/api/correlations/run", json={"window_seconds": 900})
            self.assertEqual(first_run.status_code, 200, first_run.text)
            first_data = first_run.json()
            self.assertGreater(first_data["group_count"], 0)
            self.assertGreater(first_data["related_event_count"], 1)

            listing = client.get(f"/api/correlations/groups?run_id={first_data['run_id']}").json()
            self.assertEqual(len(listing["groups"]), first_data["group_count"])
            group_id = listing["groups"][0]["id"]
            members = client.get(f"/api/correlations/groups/{group_id}/events").json()["events"]
            relationships = client.get(f"/api/correlations/groups/{group_id}/relationships").json()["relationships"]
            self.assertGreaterEqual(len(members), 2)
            self.assertTrue(relationships)
            self.assertTrue(all(member["upload_id"] and member["row_number"] and member["event"] for member in members))

            repeated = client.post("/api/correlations/run", json={"window_seconds": 900}).json()
            self.assertEqual(repeated["run_id"], first_data["run_id"])
            self.assertTrue(repeated["reused"])
            with storage.connect() as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM correlation_runs").fetchone()[0], 1)

        # A new application lifespan against the same SQLite file simulates a backend restart.
        with TestClient(app) as restarted_client:
            persisted = restarted_client.get("/api/correlations/groups").json()
            self.assertEqual(persisted["run"]["id"], first_data["run_id"])
            self.assertEqual(len(persisted["groups"]), first_data["group_count"])
            self.assertEqual(restarted_client.get("/api/dashboard/summary").json()["normalized_records"], 17)
            invalid_upload = next(item for item, _ in uploaded if item["filename"] == "invalid-login-records.csv")
            invalid_rows = restarted_client.get(
                f"/api/uploads/{invalid_upload['id']}/records?include_invalid=true"
            ).json()["records"]
            self.assertEqual(len(invalid_rows), 2)
            self.assertTrue(all(row["issue"] for row in invalid_rows))

    def test_controlled_identifier_time_and_indirect_relationships(self):
        login = b"event_id,timestamp,user_id,ip_address,device_id,event_type\n" \
                b"L1,2026-12-01T10:00:00Z,Alice,198.51.100.1,LOGIN-A,login_success\n" \
                b"L2,2026-12-01T11:00:00Z,WindowUser,198.51.100.10,WINDOW-L,login_success\n" \
                b"L3,2026-12-01T12:00:00Z,unknown,,,login_success\n" \
                b"L4,2026-12-01T13:00:00Z,isolated-login,198.51.100.44,LOGIN-Z,login_success\n"
        file_activity = json.dumps({"events": [
            {"event_id": "F1", "timestamp": "2026-12-01T10:00:30Z", "user_id": " alice ", "ip_address": "203.0.113.2", "device_id": "FILE-X", "action": "file_read"},
            {"event_id": "F2", "timestamp": "2026-12-01T11:02:00Z", "user_id": "windowuser", "ip_address": "203.0.113.10", "device_id": "WINDOW-F", "action": "file_open"},
            {"event_id": "F3", "timestamp": "2026-12-01T12:00:00Z", "user_id": "UNKNOWN", "action": "file_open"},
            {"event_id": "F4", "timestamp": "2026-12-01T13:00:00Z", "user_id": "isolated-file", "ip_address": "203.0.113.44", "device_id": "FILE-Z", "action": "file_open"},
        ]}).encode()
        process = json.dumps([{
            "event_id": "P1", "timestamp": "2026-12-01T10:01:00Z", "user_id": "bob",
            "ip_address": "192.0.2.8", "device_id": "file-x", "event_type": "process_started",
        }]).encode()
        network = json.dumps([{
            "event_id": "N1", "timestamp": "2026-12-01T10:01:30Z", "user_id": "carol",
            "ip_address": "::ffff:192.0.2.8", "device_id": "NET-1", "event_type": "connection_open",
        }]).encode()

        with TestClient(app) as client:
            self.upload_bytes(client, "controlled-login.csv", "login", login)
            self.upload_bytes(client, "controlled-files.json", "file_activity", file_activity)
            self.upload_bytes(client, "controlled-process.json", "process", process)
            self.upload_bytes(client, "controlled-network.json", "network", network)

            narrow = client.post("/api/correlations/run", json={"window_seconds": 60}).json()
            narrow_groups = client.get(f"/api/correlations/groups?run_id={narrow['run_id']}").json()["groups"]
            self.assertEqual(len(narrow_groups), 1)
            self.assertEqual(narrow_groups[0]["event_count"], 4)
            group_id = narrow_groups[0]["id"]
            members = client.get(f"/api/correlations/groups/{group_id}/events").json()["events"]
            relationships = client.get(f"/api/correlations/groups/{group_id}/relationships").json()["relationships"]
            self.assertEqual({member["connection_type"] for member in members}, {"anchor", "direct", "indirect"})
            reasons = {reason for relationship in relationships for reason in relationship["matched_identifiers"]}
            self.assertEqual(reasons, {"same_user_id", "same_device_id", "same_ip_address"})
            ip_only = next(relation for relation in relationships if relation["matched_identifiers"] == ["same_ip_address"])
            self.assertNotEqual(ip_only["left"]["upload_id"], ip_only["right"]["upload_id"])

            wide = client.post("/api/correlations/run", json={"window_seconds": 180}).json()
            wide_groups = client.get(f"/api/correlations/groups?run_id={wide['run_id']}").json()["groups"]
            self.assertEqual(len(wide_groups), 2)
            self.assertEqual(sum(group["event_count"] for group in wide_groups), 6)
            again = client.post("/api/correlations/run", json={"window_seconds": 180}).json()
            self.assertEqual(again["run_id"], wide["run_id"])
            self.assertTrue(again["reused"])

    def test_foreign_keys_and_window_validation(self):
        with TestClient(app) as client:
            with storage.connect() as db:
                self.assertEqual(db.execute("PRAGMA foreign_keys").fetchone()[0], 1)
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute("INSERT INTO records VALUES (?, ?, ?, ?, ?)", ("missing-upload", 1, "{}", "{}", None))
            self.assertEqual(client.post("/api/correlations/run", json={"window_seconds": 0}).status_code, 422)
            self.assertEqual(client.get("/api/correlations/groups/not-a-group/events").status_code, 404)


if __name__ == "__main__":
    unittest.main()
