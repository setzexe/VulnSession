import sqlite3
from contextlib import closing
from init_db import DATABASE

HEADERS = ("ID", "Time (UTC)", "User", "Action", "Shipment", "New status", "Outcome", "Reason")

def read_events(database_path, limit=20):
    # Read-only mode: the viewer can look at the log but cannot change it.
    with closing(sqlite3.connect(f"{database_path.as_uri()}?mode=ro", uri=True)) as connection:
        return connection.execute(
            """
            SELECT event_id, occurred_at,
                   COALESCE(actor_username, claimed_username || ' (claimed)'),
                   action, shipment_id, status_after, outcome, reason
            FROM audit_events
            ORDER BY event_id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

def format_table(events):
    rows = [HEADERS] + [
        tuple("-" if value is None else str(value) for value in event) for event in events
    ]
    widths = [max(len(value) for value in column) for column in zip(*rows)]
    rows.insert(1, tuple("-" * width for width in widths))
    return "\n".join(
        "  ".join(value.ljust(width) for value, width in zip(row, widths)).rstrip()
        for row in rows
    )

def main():
    try:
        events = read_events(DATABASE)
    except sqlite3.Error as error:
        print(f"Could not read the audit log: {error}")
        return 1
    print(format_table(events))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
