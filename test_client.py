import contextlib
import io
import json
import sqlite3
import tempfile
import threading
import unittest
import client
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError
from werkzeug.security import generate_password_hash
from werkzeug.serving import make_server
from app import app
from init_db import start_database

class ShipmentClientTests(unittest.TestCase):
    def run_client(self, answers):
        response = MagicMock()
        response.status = 200
        response.read.return_value = b'{"message":"ok"}'
        opener = MagicMock()
        opener.open.return_value.__enter__.return_value = response
        with patch("builtins.input", side_effect=answers), \
            patch("client.getpass.getpass", return_value="test-password"), \
            patch("client.build_opener", return_value=opener), \
            contextlib.redirect_stdout(io.StringIO()), \
            contextlib.redirect_stderr(io.StringIO()):
            result = client.main()
        return result, [call.args[0] for call in opener.open.call_args_list]

    def test_create_sends_json_post_after_login(self):
        result, requests = self.run_client(["southeast_owner", "2", "1003", "Singapore", "4"])
        self.assertEqual(result, 0)
        self.assertEqual([request.get_method() for request in requests], ["POST", "POST", "POST"])
        self.assertTrue(requests[0].full_url.endswith("/login"))
        self.assertTrue(requests[2].full_url.endswith("/logout"))
        self.assertEqual(requests[1].full_url, "http://127.0.0.1:5000/shipments")
        self.assertEqual(requests[1].get_header("Content-type"), "application/json")
        self.assertEqual(json.loads(requests[1].data), {
            "shipment_id": "SHP-1003", "destination": "Singapore"
        })

    def test_update_sends_json_patch(self):
        result, requests = self.run_client(["southeast_owner", "3", "1003", "delivered", "4"])
        self.assertEqual(result, 0)
        self.assertEqual(requests[1].get_method(), "PATCH")
        self.assertTrue(requests[1].full_url.endswith("/shipments/SHP-1003"))
        self.assertEqual(json.loads(requests[1].data), {"status": "delivered"})

    def test_invalid_number_is_not_sent(self):
        result, requests = self.run_client(["southeast_owner", "2", "../x", "4"])
        self.assertEqual(result, 0)
        self.assertEqual(len(requests), 2)
        self.assertTrue(requests[0].full_url.endswith("/login"))
        self.assertTrue(requests[1].full_url.endswith("/logout"))

    def test_failed_login_does_not_open_menu(self):
        opener = MagicMock()
        opener.open.side_effect = HTTPError(
            "http://127.0.0.1:5000/login", 401, "Unauthorized", {}, io.BytesIO(b'{"error":"Invalid login."}')
        )
        with patch("builtins.input", return_value="southeast_owner"), \
            patch("client.getpass.getpass", return_value="wrong-password"), \
            patch("client.build_opener", return_value=opener), \
            contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(client.main(), 1)
        self.assertEqual(opener.open.call_count, 1)

    def test_real_http_session_can_create_and_log_out(self):
        with tempfile.TemporaryDirectory() as directory:
            original_database = app.config["DATABASE"]
            app.config["DATABASE"] = Path(directory) / "shipments.db"
            self.addCleanup(app.config.__setitem__, "DATABASE", original_database)
            start_database(app.config["DATABASE"])
            with contextlib.closing(sqlite3.connect(app.config["DATABASE"])) as connection, connection:
                connection.execute(
                    "UPDATE users SET password_hash = ? WHERE username = ?",
                    (generate_password_hash("test-password"), "southeast_owner"),
                )
            server = make_server("127.0.0.1", 0, app)
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                output = io.StringIO()
                with patch("client.BASE_URL", f"http://127.0.0.1:{server.server_port}"), \
                    patch("builtins.input", side_effect=["southeast_owner", "2", "1003", "Singapore", "1", "1003", "4"]), \
                    patch("client.getpass.getpass", return_value="test-password"), \
                    contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
                    self.assertEqual(client.main(), 0)
                self.assertIn("HTTP 201", output.getvalue())
                self.assertIn("SHP-1003", output.getvalue())
                self.assertIn("Signed out.", output.getvalue())
                with contextlib.closing(sqlite3.connect(app.config["DATABASE"])) as connection:
                    self.assertEqual(connection.execute("SELECT COUNT(*) FROM sessions").fetchone()[0], 0)
                    self.assertEqual(connection.execute(
                        "SELECT action, outcome FROM audit_events ORDER BY event_id"
                    ).fetchall(), [
                        ("login", "success"), ("shipment.create", "success"),
                        ("shipment.view", "success"),
                    ])
            finally:
                server.shutdown()
                thread.join()
                server.server_close()

if __name__ == "__main__":
    unittest.main()
