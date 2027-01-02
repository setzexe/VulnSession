import sqlite3
import tempfile 
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from werkzeug.security import generate_password_hash
from app import SESSION_COOKIE, app
from init_db import start_database
from scripts.set_password import set_password

class AuthenticationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.password = "test-password"
        cls.password_hash = generate_password_hash(cls.password)

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        database_path = Path(self.directory.name) / "shipments.db"
        start_database(database_path)
        original_database = app.config["DATABASE"]
        self.addCleanup(app.config.__setitem__, "DATABASE", original_database)
        app.config["DATABASE"] = database_path
        with closing(sqlite3.connect(database_path)) as connection, connection:
            connection.execute("UPDATE users SET password_hash = ?", (self.password_hash,))
        self.client = app.test_client()

    def login(self, username):
        return self.client.post("/login", json={"username": username, "password": self.password})

    def test_requests_require_login_and_reject_forged_cookie(self):
        self.assertEqual(self.client.get("/shipments/SHP-1001").status_code, 401)
        self.assertEqual(self.client.post("/shipments", json={}).status_code, 401)
        self.assertEqual(self.client.patch("/shipments/SHP-1001", json={}).status_code, 401)
        self.client.set_cookie(SESSION_COOKIE, "A" * 43)
        self.assertEqual(self.client.get("/shipments/SHP-1001").status_code, 401)

    def test_invalid_or_unconfigured_credentials_are_rejected(self):
        with closing(sqlite3.connect(app.config["DATABASE"])) as connection, connection:
            connection.execute("UPDATE users SET password_hash = NULL WHERE username = ?", ("cyber_owner",))
        for username, password in (
            ("southeast_owner", "wrong-password"),
            ("unknown_user", self.password),
            ("cyber_owner", self.password),
            ("southeast_owner", "\ud800"),
        ):
            with self.subTest(username=username, password=password):
                response = self.client.post("/login", json={"username": username, "password": password})
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.json, {"error": "Invalid username or password."})

    def test_login_limit_for_known_and_unknown_names(self):
        with patch("app.time.time", return_value=1000) as clock:
            for username in ("southeast_owner", "unknown-untrusted-name"):
                for _ in range(5):
                    response = self.client.post("/login", json={
                        "username": username, "password": "wrong-password"
                    })
                    self.assertEqual(response.status_code, 401)
                response = self.client.post("/login", json={
                    "username": username, "password": self.password
                })
                self.assertEqual(response.status_code, 429)
                self.assertEqual(response.headers["Retry-After"], "300")
            self.assertEqual(self.login("exotic_owner").status_code, 200)
            clock.return_value = 1299
            self.assertEqual(self.login("southeast_owner").status_code, 429)
            clock.return_value = 1300
            self.assertEqual(self.login("southeast_owner").status_code, 200)
            self.assertEqual(self.login("unknown-untrusted-name").status_code, 401)
        with closing(sqlite3.connect(app.config["DATABASE"])) as connection:
            events = connection.execute(
                "SELECT claimed_username, reason FROM audit_events WHERE action = 'login'"
            ).fetchall()
        self.assertIn((None, "unknown_username"), events)
        self.assertIn((None, "rate_limited"), events)
        self.assertIn(("southeast_owner", "rate_limited"), events)
        self.assertNotIn("unknown-untrusted-name", str(events))

    def test_login_failure_window_and_success_clear_old_failures(self):
        with patch("app.time.time", return_value=1000) as clock:
            for _ in range(4):
                self.client.post("/login", json={"username": "southeast_owner", "password": "wrong"})
            clock.return_value = 1301
            self.assertEqual(self.client.post("/login", json={
                "username": "southeast_owner", "password": "wrong"
            }).status_code, 401)
            self.assertEqual(self.login("southeast_owner").status_code, 200)
            for _ in range(4):
                self.assertEqual(self.client.post("/login", json={
                    "username": "southeast_owner", "password": "wrong"
                }).status_code, 401)
            self.assertEqual(self.login("southeast_owner").status_code, 200)

    def test_five_minute_boundary_and_setup_preserve_lockout(self):
        with patch("app.time.time", return_value=1000) as clock:
            for _ in range(4):
                self.client.post("/login", json={"username": "southeast_owner", "password": "wrong"})
            clock.return_value = 1300
            self.assertEqual(self.client.post("/login", json={
                "username": "southeast_owner", "password": "wrong"
            }).status_code, 401)
            start_database(app.config["DATABASE"])
            self.assertEqual(self.login("southeast_owner").status_code, 429)

    def test_simultaneous_login_attempts_cannot_skip_limit(self):
        def attempt(_):
            with app.test_client() as client:
                return client.post("/login", json={
                    "username": "southeast_owner", "password": "wrong"
                }).status_code

        with ThreadPoolExecutor(max_workers=6) as executor:
            statuses = list(executor.map(attempt, range(6)))
        self.assertEqual(sorted(statuses), [401, 401, 401, 401, 401, 429])

    def test_employee_can_view_own_company_but_cannot_write(self):
        self.assertEqual(self.login("southeast_employee").status_code, 200)
        self.assertEqual(self.client.get("/shipments/SHP-1001").status_code, 200)
        self.assertEqual(self.client.get("/shipments/SHP-1002").status_code, 404)
        self.assertEqual(
            self.client.post("/shipments", json={"shipment_id": "SHP-1003", "destination": "Singapore"}).status_code,
            403,
        )
        self.assertEqual(
            self.client.patch("/shipments/SHP-1001", json={"status": "delivered"}).status_code, 403
        )
        self.assertEqual(self.client.get("/shipments/SHP-1001").json["status"], "in_transit")

    def test_owner_can_only_view_and_update_own_shipments(self):
        self.assertEqual(self.login("exotic_owner").status_code, 200)
        self.assertEqual(self.client.get("/shipments/SHP-1002").status_code, 200)
        self.assertEqual(self.client.get("/shipments/SHP-1001").status_code, 404)
        self.assertEqual(
            self.client.patch("/shipments/SHP-1001", json={"status": "delivered"}).status_code, 404
        )
        self.assertEqual(
            self.client.patch("/shipments/SHP-1002", json={"status": "delivered"}).status_code, 200
        )
        with closing(sqlite3.connect(app.config["DATABASE"])) as connection:
            status = connection.execute(
                "SELECT status FROM shipments WHERE shipment_id = ?", ("SHP-1001",)
            ).fetchone()[0]
        self.assertEqual(status, "in_transit")

    def test_owner_cannot_supply_a_different_company(self):
        self.assertEqual(self.login("exotic_owner").status_code, 200)
        response = self.client.post("/shipments", json={
            "shipment_id": "SHP-1003", "destination": "Singapore", "company_id": 1
        })
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.client.get("/shipments/SHP-1003").status_code, 404)

    def test_unassigned_shipments_are_inaccessible_and_preserved(self):
        with closing(sqlite3.connect(app.config["DATABASE"])) as connection, connection:
            connection.execute(
                "INSERT INTO shipments (shipment_id, status, destination) VALUES (?, ?, ?)",
                ("SHP-1003", "preparing", "Singapore"),
            )
        self.assertEqual(self.login("southeast_owner").status_code, 200)
        self.assertEqual(self.client.get("/shipments/SHP-1003").status_code, 404)
        self.assertEqual(
            self.client.patch("/shipments/SHP-1003", json={"status": "delivered"}).status_code, 404
        )
        with closing(sqlite3.connect(app.config["DATABASE"])) as connection:
            self.assertEqual(connection.execute(
                "SELECT status, company_id FROM shipments WHERE shipment_id = ?", ("SHP-1003",)
            ).fetchone(), ("preparing", None))

    def test_logout_revokes_server_session(self):
        response = self.login("southeast_owner")
        self.assertEqual(response.status_code, 200)
        self.assertIn("HttpOnly", response.headers["Set-Cookie"])
        self.assertIn("SameSite=Strict", response.headers["Set-Cookie"])
        token = self.client.get_cookie(SESSION_COOKIE).value
        with closing(sqlite3.connect(app.config["DATABASE"])) as connection:
            stored = connection.execute("SELECT session_hash FROM sessions").fetchone()[0]
        self.assertNotEqual(token, stored)
        self.assertEqual(self.client.post("/logout").status_code, 200)
        self.client.set_cookie(SESSION_COOKIE, token)
        self.assertEqual(self.client.get("/shipments/SHP-1001").status_code, 401)

    def test_new_login_invalidates_previous_cookie(self):
        self.assertEqual(self.login("southeast_owner").status_code, 200)
        old_token = self.client.get_cookie(SESSION_COOKIE).value
        self.assertEqual(self.login("exotic_owner").status_code, 200)
        self.assertEqual(self.client.get("/shipments/SHP-1002").status_code, 200)
        self.client.set_cookie(SESSION_COOKIE, old_token)
        self.assertEqual(self.client.get("/shipments/SHP-1001").status_code, 401)

    def test_expired_session_is_rejected(self):
        self.assertEqual(self.login("southeast_owner").status_code, 200)
        with closing(sqlite3.connect(app.config["DATABASE"])) as connection, connection:
            connection.execute("UPDATE sessions SET expires_at = 0")
        self.assertEqual(self.client.get("/shipments/SHP-1001").status_code, 401)

    def test_changing_password_revokes_sessions(self):
        self.assertEqual(self.login("southeast_owner").status_code, 200)
        self.assertTrue(set_password("southeast_owner", "new-test-only-password"))
        self.assertEqual(self.client.get("/shipments/SHP-1001").status_code, 401)
        self.assertEqual(self.login("southeast_owner").status_code, 401)
        self.assertEqual(self.client.post("/login", json={
            "username": "southeast_owner", "password": "new-test-only-password"
        }).status_code, 200)

if __name__ == "__main__":
    unittest.main()
