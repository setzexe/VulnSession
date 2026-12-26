import re
from flask import Flask

app = Flask(__name__)

shipments = {
    "SHP-1001": {
        "shipment_id": "SHP-1001",
        "status": "in_transit",
        "destination": "Singapore",
    },
    "SHP-1002": {
        "shipment_id": "SHP-1002",
        "status": "preparing",
        "destination": "China"
    }
}

@app.get("/shipments/<shipment_id>")
def get_shipment(shipment_id):
    if not re.fullmatch(r"SHP-[0-9]{4}", shipment_id):
        return {"error": "Shipment ID must look like SHP-1001."}, 400

    shipment = shipments.get(shipment_id)
    if shipment is None:
        return {"error": "This shipment was not found."}, 404

    return shipment

if __name__ == "__main__":
    app.run()
