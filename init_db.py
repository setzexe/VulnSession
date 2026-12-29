import sqlite3
from contextlib import closing
from pathlib import Path

DATABASE = Path(__file__).resolve().with_name("shipments.db")

def start_database(database_path):
    with closing(sqlite3.connect(database_path)) as connection, connection:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("BEGIN")
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS companies (
                company_id INTEGER PRIMARY KEY,
                name TEXT NOT NULL UNIQUE
            )
            """
        )
        connection.executemany(
            "INSERT INTO companies (name) VALUES (?) ON CONFLICT(name) DO NOTHING",
            [
                ("Southeast Asia Snack Market",),
                ("Exotic BLVD",),
                ("CyberSnackerance",),
            ],
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT NOT NULL UNIQUE,
                company_id INTEGER NOT NULL REFERENCES companies(company_id),
                role TEXT NOT NULL CHECK (role IN ('employee', 'owner'))
            )
            """
        )
        connection.executemany(
            """
            INSERT INTO users (username, company_id, role)
            VALUES (?, (SELECT company_id FROM companies WHERE name = ?), ?)
            ON CONFLICT(username) DO NOTHING
            """,
            [
                ("southeast_owner", "Southeast Asia Snack Market", "owner"),
                ("southeast_employee", "Southeast Asia Snack Market", "employee"),
                ("exotic_owner", "Exotic BLVD", "owner"),
                ("exotic_employee", "Exotic BLVD", "employee"),
                ("cyber_owner", "CyberSnackerance", "owner"),
                ("cyber_employee", "CyberSnackerance", "employee"),
            ],
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS shipments (
                shipment_id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                destination TEXT NOT NULL
            )
            """
        )
        columns = {row[1] for row in connection.execute("PRAGMA table_info(shipments)")}
        if "company_id" not in columns:
            connection.execute(
                "ALTER TABLE shipments ADD COLUMN company_id INTEGER REFERENCES companies(company_id)"
            )
            connection.executemany(
                """
                UPDATE shipments SET company_id = (
                    SELECT company_id FROM companies WHERE name = ?
                ) WHERE shipment_id = ? AND company_id IS NULL
                """,
                [
                    ("Southeast Asia Snack Market", "SHP-1001"),
                    ("Exotic BLVD", "SHP-1002"),
                ],
            )
        connection.executemany(
            """
            INSERT INTO shipments (shipment_id, status, destination, company_id)
            VALUES (?, ?, ?, (SELECT company_id FROM companies WHERE name = ?))
            ON CONFLICT(shipment_id) DO NOTHING
            """,
            [
                ("SHP-1001", "in_transit", "Singapore", "Southeast Asia Snack Market"),
                ("SHP-1002", "preparing", "China", "Exotic BLVD"),
            ],
        )

if __name__ == "__main__":
    start_database(DATABASE)
    print(f"Database ready: {DATABASE}")
