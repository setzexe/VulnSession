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
        user_columns = {row[1] for row in connection.execute("PRAGMA table_info(users)")}
        if "password_hash" not in user_columns:
            connection.execute("ALTER TABLE users ADD COLUMN password_hash TEXT")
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
            CREATE TABLE IF NOT EXISTS sessions (
                session_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                expires_at INTEGER NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS login_failures (
                username TEXT NOT NULL,
                failed_at REAL NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS login_lockouts (
                username TEXT PRIMARY KEY,
                blocked_until REAL NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS audit_events (
                event_id INTEGER PRIMARY KEY,
                occurred_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                action TEXT NOT NULL,
                outcome TEXT NOT NULL CHECK (outcome IN ('success', 'denied', 'unavailable', 'failed')),
                actor_user_id INTEGER,
                actor_username TEXT,
                actor_company_id INTEGER,
                claimed_username TEXT,
                shipment_id TEXT,
                status_after TEXT,
                reason TEXT
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS shipments (
                shipment_id TEXT NOT NULL,
                status TEXT NOT NULL,
                destination TEXT NOT NULL,
                company_id INTEGER REFERENCES companies(company_id),
                UNIQUE (company_id, shipment_id)
            )
            """
        )
        shipment_info = connection.execute("PRAGMA table_info(shipments)").fetchall()
        columns = {row[1] for row in shipment_info}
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
        if any(row[1] == "shipment_id" and row[5] for row in shipment_info):
            connection.execute(
                """
                CREATE TABLE shipments_scoped (
                    shipment_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    destination TEXT NOT NULL,
                    company_id INTEGER REFERENCES companies(company_id),
                    UNIQUE (company_id, shipment_id)
                )
                """
            )
            connection.execute(
                """
                INSERT INTO shipments_scoped (shipment_id, status, destination, company_id)
                SELECT shipment_id, status, destination, company_id FROM shipments
                """
            )
            connection.execute("DROP TABLE shipments")
            connection.execute("ALTER TABLE shipments_scoped RENAME TO shipments")
        connection.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS shipments_unassigned_id
            ON shipments (shipment_id) WHERE company_id IS NULL
            """
        )
        connection.executemany(
            """
            INSERT INTO shipments (shipment_id, status, destination, company_id)
            SELECT ?, ?, ?, (SELECT company_id FROM companies WHERE name = ?)
            WHERE NOT EXISTS (SELECT 1 FROM shipments WHERE shipment_id = ?)
            """,
            [
                ("SHP-1001", "in_transit", "Singapore", "Southeast Asia Snack Market", "SHP-1001"),
                ("SHP-1002", "preparing", "China", "Exotic BLVD", "SHP-1002"),
            ],
        )

if __name__ == "__main__":
    start_database(DATABASE)
    print(f"Database ready: {DATABASE}")
