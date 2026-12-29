import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from app import app
from init_db import start_database

class ShipmentApiTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        database_path = Path(self.directory.name) / "shipments.db"
        start_database(database_path)
        original_database = app.config["DATABASE"]
        self.addCleanup(app.config.__setitem__, "DATABASE", original_database)
        app.config["DATABASE"] = database_path
        self.client = app.test_client()

    def test_existing_shipments(self):
        for number in ("1001", "1002"):
            with self.subTest(number=number):
                response = self.client.get(f"/shipments/SHP-{number}")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json["shipment_id"], f"SHP-{number}")

    def test_unknown_shipment(self):
        response = self.client.get("/shipments/SHP-9999")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json, {"error": "This shipment was not found."})

    def test_invalid_shipment_id(self):
        response = self.client.get("/shipments/SHP-abc")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json, {"error": "Shipment ID must look like SHP-1001."})

    def test_api_reads_the_database(self):
        with closing(sqlite3.connect(app.config["DATABASE"])) as connection, connection:
            connection.execute(
                "UPDATE shipments SET status = ? WHERE shipment_id = ?",
                ("delivered", "SHP-1001"),
            )
        response = self.client.get("/shipments/SHP-1001")
        self.assertEqual(response.json["status"], "delivered")

    def test_initialization_preserves_existing_shipments(self):
        with closing(sqlite3.connect(app.config["DATABASE"])) as connection, connection:
            connection.execute(
                "UPDATE shipments SET status = ? WHERE shipment_id = ?",
                ("delivered", "SHP-1001"),
            )
        start_database(app.config["DATABASE"])
        response = self.client.get("/shipments/SHP-1001")
        self.assertEqual(response.json["status"], "delivered")

    def test_create_shipment_and_read_it_back(self):
        response = self.client.post(
            "/shipments", json={"shipment_id": "SHP-1003", "destination": " Singapore "}
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json, {
            "shipment_id": "SHP-1003", "destination": "Singapore", "status": "preparing"
        })
        self.assertEqual(self.client.get("/shipments/SHP-1003").json, response.json)

    def test_new_shipment_is_unassigned_until_authentication_exists(self):
        response = self.client.post(
            "/shipments", json={"shipment_id": "SHP-1003", "destination": "Singapore"}
        )
        self.assertEqual(response.status_code, 201)
        with closing(sqlite3.connect(app.config["DATABASE"])) as connection:
            company_id = connection.execute(
                "SELECT company_id FROM shipments WHERE shipment_id = ?", ("SHP-1003",)
            ).fetchone()[0]
        self.assertIsNone(company_id)

    def test_duplicate_shipment_does_not_change_existing_record(self):
        original = self.client.get("/shipments/SHP-1001").json
        response = self.client.post(
            "/shipments", json={"shipment_id": "SHP-1001", "destination": "Elsewhere"}
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.client.get("/shipments/SHP-1001").json, original)

    def test_create_rejects_invalid_fields(self):
        invalid_bodies = [
            {"shipment_id": "bad", "destination": "Singapore"},
            {"shipment_id": 1003, "destination": "Singapore"},
            {"shipment_id": "SHP-1003", "destination": "  "},
            {"shipment_id": "SHP-1003", "destination": "x" * 101},
            {"shipment_id": "SHP-1003", "destination": None},
            {"shipment_id": "SHP-1003", "destination": "\ud800"},
            {"shipment_id": "SHP-1003", "destination": "Singapore\0"},
            {"shipment_id": "SHP-1003"},
            {"shipment_id": "SHP-1003", "destination": "Singapore", "status": "delivered"},
        ]
        for body in invalid_bodies:
            with self.subTest(body=body):
                self.assertEqual(self.client.post("/shipments", json=body).status_code, 400)
        self.assertEqual(self.client.get("/shipments/SHP-1003").status_code, 404)

    def test_write_requests_require_valid_json_objects(self):
        for method, path in (
            (self.client.post, "/shipments"),
            (self.client.patch, "/shipments/SHP-1001"),
        ):
            with self.subTest(path=path):
                self.assertEqual(method(path, data="{}").status_code, 415)
                self.assertEqual(
                    method(path, data="{", content_type="application/json").status_code, 400
                )
                self.assertEqual(method(path, json=[]).status_code, 400)

    def test_update_shipment_and_read_it_back(self):
        response = self.client.patch("/shipments/SHP-1001", json={"status": "delivered"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json, {"shipment_id": "SHP-1001", "status": "delivered"})
        self.assertEqual(self.client.get("/shipments/SHP-1001").json["status"], "delivered")

    def test_update_rejects_invalid_status_and_unknown_shipment(self):
        for body in ({"status": "lost"}, {"status": []}, {}, {"status": "delivered", "extra": 1}):
            with self.subTest(body=body):
                self.assertEqual(self.client.patch("/shipments/SHP-1001", json=body).status_code, 400)
                self.assertEqual(self.client.get("/shipments/SHP-1001").json["status"], "in_transit")
                self.assertEqual(self.client.patch("/shipments/SHP-9999", json={"status": "delivered"}).status_code, 404)
                self.assertEqual(self.client.patch("/shipments/bad", json={"status": "delivered"}).status_code, 400)

if __name__ == "__main__":
    unittest.main()
