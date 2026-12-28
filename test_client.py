import contextlib
import io
import json
import unittest
import client
from unittest.mock import MagicMock, patch

class ShipmentClientTests(unittest.TestCase):
    def test_create_sends_json_post(self):
        response = MagicMock()
        response.status = 201
        response.read.return_value = b'{"status":"preparing"}'
        with patch("builtins.input", side_effect=["2", "1003", "Singapore"]), \
            patch("client.urlopen") as open_url, \
            contextlib.redirect_stdout(io.StringIO()):
                open_url.return_value.__enter__.return_value = response
                self.assertEqual(client.main(), 0)
        request = open_url.call_args.args[0]
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.full_url, "http://127.0.0.1:5000/shipments")
        self.assertEqual(request.get_header("Content-type"), "application/json")
        self.assertEqual(json.loads(request.data), {"shipment_id": "SHP-1003", "destination": "Singapore"})

    def test_update_sends_json_patch(self):
        response = MagicMock()
        response.status = 200
        response.read.return_value = b'{"status":"delivered"}'
        with patch("builtins.input", side_effect=["3", "1003", "delivered"]), \
            patch("client.urlopen") as open_url, \
            contextlib.redirect_stdout(io.StringIO()):
                open_url.return_value.__enter__.return_value = response
                self.assertEqual(client.main(), 0)
        request = open_url.call_args.args[0]
        self.assertEqual(request.get_method(), "PATCH")
        self.assertEqual(request.full_url, "http://127.0.0.1:5000/shipments/SHP-1003")
        self.assertEqual(json.loads(request.data), {"status": "delivered"})

    def test_invalid_number_is_not_sent(self):
        with patch("builtins.input", side_effect=["2", "../x"]), \
            patch("client.urlopen") as open_url, \
            contextlib.redirect_stdout(io.StringIO()), \
            contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(client.main(), 1)
        open_url.assert_not_called()

if __name__ == "__main__":
    unittest.main()
