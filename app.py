import re
import sqlite3
from contextlib import closing
from pathlib import Path
from flask import Flask, request
from werkzeug.exceptions import BadRequest 

app = Flask(__name__)
app.config["DATABASE"] = Path(__file__).resolve().with_name("shipments.db")
STATUSES = {"preparing", "in_transit", "delivered"} 

def valid_shipment_id(shipment_id):
    return isinstance(shipment_id, str) and re.fullmatch(r"SHP-[0-9]{4}", shipment_id) is not None

def connect_database():
    database_uri = Path(app.config["DATABASE"]).resolve().as_uri() + "?mode=rw"
    connection = sqlite3.connect(database_uri, uri=True)
    connection.execute("PRAGMA foreign_keys = ON")
    return connection 

def read_json_object():
    if not request.is_json:
        return None, ({"error": "Content-Type must be application/json."}, 415)
    try:
        data = request.get_json()
    except BadRequest:
        return None, ({"error": "Invalid JSON."}, 400)
    if not isinstance(data, dict):
        return None, ({"error": "The JSON body must be an dictionary object; not an array or other type."}, 400)
    return data, None

@app.get("/shipments/<shipment_id>")
def get_shipment(shipment_id):
    if not valid_shipment_id(shipment_id):
        return {"error": "Shipment ID must look like SHP-1001."}, 400

    with closing(connect_database()) as connection:
        connection.row_factory = sqlite3.Row
        shipment = connection.execute(
            "SELECT shipment_id, status, destination FROM shipments WHERE shipment_id = ?",
            (shipment_id,),
        ).fetchone()

    if shipment is None:
        return {"error": "This shipment was not found."}, 404

    return dict(shipment)

@app.post("/shipments")
def create_shipment():
    data, error = read_json_object()
    if error is not None:
        return error
    if set(data) != {"shipment_id", "destination"}:
        return {"error": "Provide shipment_id and destination only."}, 400

    shipment_id = data["shipment_id"]
    destination = data["destination"]
    if not valid_shipment_id(shipment_id):
        return {"error": "Shipment ID must look like SHP-1001."}, 400
    if (not isinstance(destination, str) or not 1 <= len(destination.strip()) <= 100 or not destination.strip().isprintable()):
        return {"error": "Destination must be 1 to 100 printable characters."}, 400
    destination = destination.strip()

    with closing(connect_database()) as connection, connection:
        result = connection.execute(
            """
            INSERT INTO shipments (shipment_id, status, destination)
            VALUES (?, ?, ?)
            ON CONFLICT(shipment_id) DO NOTHING
            """,
            (shipment_id, "preparing", destination),
        )
        if result.rowcount == 0:
            return {"error": "This shipment already exists."}, 409

    return {"shipment_id": shipment_id, "status": "preparing", "destination": destination}, 201

@app.patch("/shipments/<shipment_id>")
def update_shipment(shipment_id):
    if not valid_shipment_id(shipment_id):
        return {"error": "Shipment ID must look like SHP-1001."}, 400
    data, error = read_json_object()
    if error is not None:
        return error
    if set(data) != {"status"}:
        return {"error": "Only provide the status."}, 400

    status = data["status"]
    if not isinstance(status, str) or status not in STATUSES:
        return {"error": "Status must be preparing, in_transit, or delivered."}, 400

    with closing(connect_database()) as connection, connection:
        result = connection.execute(
            "UPDATE shipments SET status = ? WHERE shipment_id = ?",
            (status, shipment_id),
        )
        if result.rowcount == 0:
            return {"error": "This shipment was not found."}, 404

    return {"shipment_id": shipment_id, "status": status}

if __name__ == "__main__":
    app.run()
