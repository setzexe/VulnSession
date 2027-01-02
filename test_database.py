import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from app import app, connect_database
from init_db import start_database

class DatabaseMigrationTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.database = Path(self.directory.name) / "shipments.db"

    def test_existing_shipments_are_preserved_and_assigned(self):
        with closing(sqlite3.connect(self.database)) as connection, connection:
            connection.execute(
                "CREATE TABLE shipments (shipment_id TEXT PRIMARY KEY, status TEXT NOT NULL, destination TEXT NOT NULL)"
            )
            connection.executemany(
                "INSERT INTO shipments VALUES (?, ?, ?)",
                [
                    ("SHP-1001", "delivered", "Bangkok"),
                    ("SHP-1002", "in_transit", "Tokyo"),
                    ("SHP-1003", "preparing", "Jakarta"),
                ],
            )

        start_database(self.database)
        with closing(sqlite3.connect(self.database)) as connection, connection:
            rows = connection.execute(
                """
                SELECT shipments.shipment_id, shipments.status, shipments.destination, companies.name
                FROM shipments LEFT JOIN companies ON shipments.company_id = companies.company_id
                ORDER BY shipments.shipment_id
                """
            ).fetchall()
            self.assertEqual(rows, [
                ("SHP-1001", "delivered", "Bangkok", "Southeast Asia Snack Market"),
                ("SHP-1002", "in_transit", "Tokyo", "Exotic BLVD"),
                ("SHP-1003", "preparing", "Jakarta", None),
            ])
            users = connection.execute(
                """
                SELECT companies.name, users.role FROM users
                JOIN companies ON users.company_id = companies.company_id
                ORDER BY companies.name, users.role
                """
            ).fetchall()
            self.assertEqual(users, [
                (company, role)
                for company in ("CyberSnackerance", "Exotic BLVD", "Southeast Asia Snack Market")
                for role in ("employee", "owner")
            ])
            connection.execute(
                "UPDATE shipments SET company_id = NULL WHERE shipment_id = ?",
                ("SHP-1001",),
            )

        start_database(self.database)
        with closing(sqlite3.connect(self.database)) as connection:
            self.assertIsNone(connection.execute(
                "SELECT company_id FROM shipments WHERE shipment_id = ?", ("SHP-1001",)
            ).fetchone()[0])
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM users").fetchone()[0], 6)

    def test_failed_migration_rolls_back_changes(self):
        with closing(sqlite3.connect(self.database)) as connection, connection:
            connection.execute("CREATE TABLE users (user_id INTEGER PRIMARY KEY)")

        with self.assertRaises(sqlite3.OperationalError):
            start_database(self.database)

        with closing(sqlite3.connect(self.database)) as connection:
            tables = connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
            ).fetchall()
            self.assertEqual(tables, [("users",)])

    def test_migrates_existing_owned_and_unassigned_shipments(self):
        with closing(sqlite3.connect(self.database)) as connection, connection:
            connection.execute("CREATE TABLE companies (company_id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE)")
            connection.executemany("INSERT INTO companies VALUES (?, ?)", [
                (1, "Southeast Asia Snack Market"), (2, "Exotic BLVD")
            ])
            connection.execute(
                "CREATE TABLE shipments (shipment_id TEXT PRIMARY KEY, status TEXT NOT NULL, "
                "destination TEXT NOT NULL, company_id INTEGER REFERENCES companies(company_id))"
            )
            original = [
                ("SHP-1001", "delivered", "Bangkok", 1),
                ("SHP-1002", "in_transit", "Tokyo", 2),
                ("SHP-1003", "preparing", "Jakarta", None),
            ]
            connection.executemany("INSERT INTO shipments VALUES (?, ?, ?, ?)", original)

        start_database(self.database)
        start_database(self.database)
        with closing(sqlite3.connect(self.database)) as connection, connection:
            self.assertEqual(connection.execute(
                "SELECT shipment_id, status, destination, company_id FROM shipments ORDER BY shipment_id"
            ).fetchall(), original)
            connection.execute(
                "INSERT INTO shipments VALUES (?, ?, ?, ?)", ("SHP-1002", "preparing", "Singapore", 1)
            )
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "INSERT INTO shipments VALUES (?, ?, ?, ?)", ("SHP-1002", "preparing", "Singapore", 1)
                )
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "INSERT INTO shipments VALUES (?, ?, ?, ?)", ("SHP-1003", "preparing", "Singapore", None)
                )
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])

        start_database(self.database)
        with closing(sqlite3.connect(self.database)) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM shipments").fetchone()[0], 4)

    def test_failed_shipment_rebuild_preserves_original_data(self):
        with closing(sqlite3.connect(self.database)) as connection, connection:
            connection.execute(
                "CREATE TABLE shipments (shipment_id TEXT PRIMARY KEY, status TEXT NOT NULL, "
                "destination TEXT NOT NULL)"
            )
            connection.execute("INSERT INTO shipments VALUES (NULL, 'preparing', 'Singapore')")
        with self.assertRaises(sqlite3.IntegrityError):
            start_database(self.database)
        with closing(sqlite3.connect(self.database)) as connection:
            self.assertEqual(connection.execute("SELECT * FROM shipments").fetchall(), [
                (None, "preparing", "Singapore")
            ])
            self.assertEqual(
                [row[1] for row in connection.execute("PRAGMA table_info(shipments)")],
                ["shipment_id", "status", "destination"],
            )

    def test_api_connections_enforce_company_references(self):
        start_database(self.database)
        original_database = app.config["DATABASE"]
        self.addCleanup(app.config.__setitem__, "DATABASE", original_database)
        app.config["DATABASE"] = self.database

        with closing(connect_database()) as connection:
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "INSERT INTO users (username, company_id, role) VALUES (?, ?, ?)",
                    ("unknown_employee", 999, "employee"),
                )
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "INSERT INTO shipments (shipment_id, status, destination, company_id) VALUES (?, ?, ?, ?)",
                    ("SHP-9999", "preparing", "Singapore", 999),
                )

    def test_existing_users_gain_password_field_without_being_replaced(self):
        with closing(sqlite3.connect(self.database)) as connection, connection:
            connection.execute(
                "CREATE TABLE companies (company_id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE)"
            )
            connection.execute(
                """
                CREATE TABLE users (
                    user_id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE,
                    company_id INTEGER NOT NULL REFERENCES companies(company_id),
                    role TEXT NOT NULL CHECK (role IN ('employee', 'owner'))
                )
                """
            )
            connection.execute(
                "INSERT INTO companies (company_id, name) VALUES (?, ?)",
                (42, "Southeast Asia Snack Market"),
            )
            connection.execute(
                "INSERT INTO users (user_id, username, company_id, role) VALUES (?, ?, ?, ?)",
                (7, "southeast_owner", 42, "employee"),
            )

        start_database(self.database)
        with closing(sqlite3.connect(self.database)) as connection, connection:
            self.assertEqual(connection.execute(
                "SELECT user_id, company_id, role, password_hash FROM users WHERE username = ?",
                ("southeast_owner",),
            ).fetchone(), (7, 42, "employee", None))
            connection.execute(
                "UPDATE users SET password_hash = ? WHERE username = ?",
                ("existing-hash", "southeast_owner"),
            )

        start_database(self.database)
        with closing(sqlite3.connect(self.database)) as connection:
            self.assertEqual(connection.execute(
                "SELECT password_hash FROM users WHERE username = ?", ("southeast_owner",)
            ).fetchone()[0], "existing-hash")

if __name__ == "__main__":
    unittest.main()
