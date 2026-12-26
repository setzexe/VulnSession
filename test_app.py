import unittest
from app import app

class ShipmentApiTests(unittest.TestCase):
    def setUp(self):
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
        self.assertEqual(response.json, {"error": "Shipment not found."})

    def test_invalid_shipment_id(self):
        response = self.client.get("/shipments/SHP-abc")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json, {"error": "Shipment ID must look like SHP-1001."})

if __name__ == "__main__":
    unittest.main()
