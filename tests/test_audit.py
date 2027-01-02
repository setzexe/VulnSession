import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from werkzeug.security import generate_password_hash
from app import SESSION_COOKIE, app
from scripts.detect import find_alerts, read_log
from init_db import start_database
from scripts.view_audit import format_table, read_events

class AuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.password = "audit-test-password"
        cls.password_hash = generate_password_hash(cls.password)

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        database = Path(self.directory.name) / "shipments.db"
        start_database(database)
        old_database = app.config["DATABASE"]
        old_testing = app.config["TESTING"]
        self.addCleanup(app.config.__setitem__, "DATABASE", old_database)
        self.addCleanup(app.config.__setitem__, "TESTING", old_testing)
        app.config["DATABASE"] = database
        app.config["TESTING"] = True
        with closing(sqlite3.connect(database)) as connection, connection:
            connection.execute("UPDATE users SET password_hash = ?", (self.password_hash,))
        self.client = app.test_client()

    def login(self, username="southeast_owner", password=None):
        return self.client.post("/login", json={
            "username": username, "password": self.password if password is None else password
        })

    def events(self):
        with closing(sqlite3.connect(app.config["DATABASE"])) as connection:
            connection.row_factory = sqlite3.Row
            return [dict(row) for row in connection.execute(
                "SELECT * FROM audit_events ORDER BY event_id"
            ).fetchall()]

    def reject_audits(self):
        with closing(sqlite3.connect(app.config["DATABASE"])) as connection, connection:
            connection.execute(
                "CREATE TRIGGER reject_audits BEFORE INSERT ON audit_events "
                "BEGIN SELECT RAISE(FAIL, 'audit unavailable'); END"
            )

    def test_login_and_shipment_events_record_what_happened(self):
        self.assertEqual(self.login().status_code, 200)
        self.assertEqual(self.client.get("/shipments/SHP-1001").status_code, 200)
        self.assertEqual(self.client.post("/shipments", json={
            "shipment_id": "SHP-1003", "destination": "private-destination"
        }).status_code, 201)
        self.assertEqual(
            self.client.patch("/shipments/SHP-1003", json={"status": "delivered"}).status_code, 200
        )

        events = self.events()
        self.assertEqual([event["action"] for event in events], [
            "login", "shipment.view", "shipment.create", "shipment.update"
        ])
        self.assertEqual([event["outcome"] for event in events], ["success"] * 4)
        self.assertTrue(all(event["actor_username"] == "southeast_owner" for event in events))
        self.assertTrue(all(event["actor_user_id"] is not None for event in events))
        self.assertTrue(all(event["actor_company_id"] is not None for event in events))
        self.assertEqual(events[1]["shipment_id"], "SHP-1001")
        self.assertEqual(events[2]["shipment_id"], "SHP-1003")
        self.assertEqual(events[2]["status_after"], "preparing")
        self.assertEqual(events[3]["status_after"], "delivered")
        for event in events:
            timestamp = datetime.fromisoformat(event["occurred_at"].replace("Z", "+00:00"))
            self.assertEqual(timestamp.utcoffset(), timedelta(0))
        self.assertNotIn("private-destination", str(events))
        self.assertNotIn(self.password, str(events))
        self.assertNotIn(self.client.get_cookie(SESSION_COOKIE).value, str(events))

    def test_failed_logins_distinguish_claimed_username_from_verified_actor(self):
        self.assertEqual(self.login(password="incorrect-password").status_code, 401)
        self.assertEqual(self.login(username="unknown-untrusted-name").status_code, 401)
        events = self.events()
        self.assertEqual([event["outcome"] for event in events], ["denied", "denied"])
        self.assertTrue(all(event["actor_username"] is None for event in events))
        self.assertEqual([event["reason"] for event in events], ["invalid_credentials", "unknown_username"])
        self.assertEqual(events[0]["claimed_username"], "southeast_owner")
        self.assertIsNone(events[1]["claimed_username"])
        self.assertNotIn("incorrect-password", str(events))
        self.assertNotIn("unknown-untrusted-name", str(events))

    def test_denials_and_ambiguous_not_found_are_recorded(self):
        self.assertEqual(self.client.get("/shipments/SHP-1001").status_code, 401)
        self.assertEqual(self.login("southeast_employee").status_code, 200)
        self.assertEqual(
            self.client.patch("/shipments/SHP-1001", json={"status": "delivered"}).status_code, 403
        )
        self.assertEqual(self.client.get("/shipments/SHP-1002").status_code, 404)
        self.assertEqual(self.client.get("/shipments/SHP-9999").status_code, 404)
        self.assertEqual(self.client.post("/shipments", json={
            "shipment_id": "SHP-1003", "destination": "Singapore"
        }).status_code, 403)
        events = self.events()
        self.assertEqual((events[0]["outcome"], events[0]["reason"]), ("denied", "authentication_required"))
        self.assertIsNone(events[0]["actor_username"])
        self.assertEqual(events[0]["shipment_id"], "SHP-1001")
        self.assertEqual((events[2]["outcome"], events[2]["reason"]), ("denied", "role_forbidden"))
        self.assertEqual(events[2]["shipment_id"], "SHP-1001")
        self.assertEqual(events[2]["actor_username"], "southeast_employee")
        for event in events[3:5]:
            self.assertEqual((event["outcome"], event["reason"]), ("unavailable", "not_found_or_inaccessible"))
        self.assertEqual((events[5]["outcome"], events[5]["reason"]), ("denied", "role_forbidden"))
        self.assertIsNone(events[5]["shipment_id"])

    def test_invalid_and_duplicate_requests_are_recorded(self):
        self.assertEqual(self.login().status_code, 200)
        self.assertEqual(self.client.post("/shipments", data="{}").status_code, 415)
        self.assertEqual(self.client.post("/shipments", json={
            "shipment_id": "SHP-1001", "destination": "Singapore"
        }).status_code, 409)
        events = self.events()
        self.assertEqual((events[1]["outcome"], events[1]["reason"]), ("failed", "invalid_request"))
        self.assertIsNone(events[1]["shipment_id"])
        self.assertEqual((events[2]["outcome"], events[2]["reason"]), ("failed", "already_exists"))
        self.assertEqual(events[2]["shipment_id"], "SHP-1001")

    def test_untrusted_ids_and_cookies_are_not_copied_into_events(self):
        self.client.set_cookie(SESSION_COOKIE, "A" * 43)
        self.assertEqual(self.client.get("/shipments/not-a-shipment").status_code, 401)
        event = self.events()[0]
        self.assertIsNone(event["shipment_id"])
        self.assertNotIn("not-a-shipment", str(event))
        self.assertNotIn("A" * 43, str(event))

    def test_viewer_shows_newest_first_and_marks_claimed_usernames(self):
        self.login(password="incorrect-password")
        self.login()
        events = read_events(app.config["DATABASE"])
        self.assertEqual([event[2] for event in events], [
            "southeast_owner", "southeast_owner (claimed)"
        ])
        self.assertIn("invalid_credentials", format_table(events))

    def test_viewer_filters_combine_and_read_oldest_first(self):
        self.login(password="incorrect-password")
        self.login("southeast_employee")
        self.client.get("/shipments/SHP-1001")
        self.client.patch("/shipments/SHP-1001", json={"status": "delivered"})
        self.login()
        database = app.config["DATABASE"]
        self.assertEqual(
            [event[4] for event in read_events(database, shipment_id="SHP-1001")],
            ["shipment.view", "shipment.update"],
        )
        self.assertEqual(
            [event[2] for event in read_events(database, user="southeast_owner")],
            ["southeast_owner (claimed)", "southeast_owner"],
        )
        denied = read_events(database, user="southeast_employee", outcome="denied")
        self.assertEqual([event[4] for event in denied], ["shipment.update"])

    def test_viewer_shows_actor_company_without_assigning_claimed_logins(self):
        self.login(password="incorrect-password")
        self.assertEqual(self.login().status_code, 200)
        self.client.post("/shipments", json={"shipment_id": "SHP-1002", "destination": "Singapore"})
        self.assertEqual(self.login("exotic_owner").status_code, 200)
        self.client.get("/shipments/SHP-1002")
        events = read_events(app.config["DATABASE"], shipment_id="SHP-1002")
        self.assertEqual([event[3] for event in events], ["Southeast Asia Snack Market", "Exotic BLVD"])
        self.assertIsNone(read_events(app.config["DATABASE"], user="southeast_owner")[0][3])
        self.assertIn("Actor company", format_table(events))

    def test_detection_flags_repeated_failures_and_blocked_requests(self):
        database = app.config["DATABASE"]
        for _ in range(4):
            self.login(password="incorrect-password")
        self.login("southeast_employee")
        self.client.patch("/shipments/SHP-1001", json={"status": "delivered"})
        self.client.get("/shipments/SHP-1002")
        self.assertEqual(find_alerts(read_log(database)), [])
        self.login(password="incorrect-password")
        self.client.get("/shipments/SHP-9999")
        self.assertEqual(
            [(rule, user, len(events)) for rule, user, events in find_alerts(read_log(database))],
            [
                ("Repeated failed logins", "southeast_owner", 5),
                ("Repeated blocked requests", "southeast_employee", 3),
            ],
        )

    def test_detection_window_includes_five_minutes_and_groups_one_burst(self):
        def failures(*seconds):
            return [{
                "event_id": number, "action": "login", "outcome": "denied",
                "actor_username": None, "claimed_username": "southeast_owner",
                "reason": "invalid_credentials",
                "occurred_at": f"2026-01-01T00:{second // 60:02}:{second % 60:02}.000Z",
            } for number, second in enumerate(seconds, 1)]
        self.assertEqual(len(find_alerts(failures(0, 60, 120, 180, 300))), 1)
        self.assertEqual(find_alerts(failures(0, 60, 120, 180, 301)), [])
        alerts = find_alerts(failures(0, 1, 2, 3, 4, 5, 6))
        self.assertEqual([len(events) for _, _, events in alerts], [7])

    def test_detection_does_not_count_rate_limited_attempts_as_failed_passwords(self):
        for _ in range(5):
            self.login(password="incorrect-password")
        self.assertEqual(self.login().status_code, 429)
        alerts = find_alerts(read_log(app.config["DATABASE"]))
        self.assertEqual([(rule, len(events)) for rule, _, events in alerts], [
            ("Repeated failed logins", 5)
        ])
        self.assertEqual(self.events()[-1]["reason"], "rate_limited")

    def test_running_database_setup_again_preserves_events(self):
        self.assertEqual(self.login().status_code, 200)
        original_events = self.events()
        start_database(app.config["DATABASE"])
        self.assertEqual(self.events(), original_events)

    def test_audit_failure_rolls_back_shipment_changes(self):
        self.assertEqual(self.login().status_code, 200)
        self.reject_audits()
        with self.assertRaises(sqlite3.IntegrityError):
            self.client.post("/shipments", json={
                "shipment_id": "SHP-1003", "destination": "Singapore"
            })
        with self.assertRaises(sqlite3.IntegrityError):
            self.client.patch("/shipments/SHP-1001", json={"status": "delivered"})
        with closing(sqlite3.connect(app.config["DATABASE"])) as connection:
            self.assertIsNone(connection.execute(
                "SELECT shipment_id FROM shipments WHERE shipment_id = ?", ("SHP-1003",)
            ).fetchone())
            self.assertEqual(connection.execute(
                "SELECT status FROM shipments WHERE shipment_id = ?", ("SHP-1001",)
            ).fetchone()[0], "in_transit")

    def test_audit_failure_rolls_back_login_session(self):
        self.reject_audits()
        with self.assertRaises(sqlite3.IntegrityError):
            self.login()
        with closing(sqlite3.connect(app.config["DATABASE"])) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM sessions").fetchone()[0], 0)
        self.assertIsNone(self.client.get_cookie(SESSION_COOKIE))

    def test_audit_failure_rolls_back_failed_login_count(self):
        self.reject_audits()
        with self.assertRaises(sqlite3.IntegrityError):
            self.login(password="incorrect-password")
        with closing(sqlite3.connect(app.config["DATABASE"])) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM login_failures").fetchone()[0], 0)

    def test_audit_failure_prevents_unlogged_read(self):
        self.assertEqual(self.login().status_code, 200)
        self.reject_audits()
        with self.assertRaises(sqlite3.IntegrityError):
            self.client.get("/shipments/SHP-1001")

if __name__ == "__main__":
    unittest.main()
