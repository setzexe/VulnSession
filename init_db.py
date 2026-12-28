import sqlite3
from contextlib import closing
from pathlib import Path

DATABASE = Path(__file__).resolve().with_name("shipments.db")

def start_database(database_path):
    with closing(sqlite3.connect(database_path)) as connection, connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS shipments (
                shipment_id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                destination TEXT NOT NULL
            )
            """
        )
        connection.executemany(
            """
            INSERT INTO shipments (shipment_id, status, destination)
            VALUES (?, ?, ?)
            ON CONFLICT(shipment_id) DO NOTHING
            """,
            [
                ("SHP-1001", "in_transit", "Singapore"),
                ("SHP-1002", "preparing", "China"),
            ],
        )

if __name__ == "__main__":
    start_database(DATABASE)
    print(f"Database ready: {DATABASE}")
