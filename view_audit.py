import argparse
import re
import sqlite3
from contextlib import closing
from init_db import DATABASE

HEADERS = ("ID", "Time (UTC)", "User", "Actor company", "Action", "Shipment", "New status", "Outcome", "Reason")

def read_events(database_path, user=None, shipment_id=None, outcome=None):
    conditions = []
    values = []
    if user is not None:
        conditions.append("COALESCE(actor_username, claimed_username) = ?")
        values.append(user)
    if shipment_id is not None:
        conditions.append("audit_events.shipment_id = ?")
        values.append(shipment_id)
    if outcome is not None:
        conditions.append("outcome = ?")
        values.append(outcome)

    if conditions:
        ending = f"WHERE {' AND '.join(conditions)} ORDER BY event_id"
    else:
        ending = "ORDER BY event_id DESC LIMIT 20"

    with closing(sqlite3.connect(f"{database_path.as_uri()}?mode=ro", uri=True)) as connection:
        return connection.execute(
            f"""
            SELECT event_id, occurred_at,
                   COALESCE(actor_username, claimed_username || ' (claimed)'), companies.name,
                   action, audit_events.shipment_id, status_after, outcome, reason
            FROM audit_events
            LEFT JOIN companies ON companies.company_id = audit_events.actor_company_id
            {ending}
            """,
            values,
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

def shipment_argument(text):
    number = text.upper().removeprefix("SHP-")
    if not re.fullmatch(r"[0-9]{4}", number):
        raise argparse.ArgumentTypeError("use four digits, such as 1001 or SHP-1001")
    return f"SHP-{number}"

def main():
    parser = argparse.ArgumentParser(description=
        "View the audit log. With no filters, this will show the 20 newest events. "
        "With filters, this will show every match (oldest first)."
    )
    parser.add_argument("--user", help="username, including failed logins that claimed it")
    parser.add_argument("--shipment", type=shipment_argument, help="1001 or SHP-1001")
    parser.add_argument("--outcome", choices=("success", "denied", "unavailable", "failed"))
    args = parser.parse_args()
    try:
        events = read_events(DATABASE, args.user, args.shipment, args.outcome)
    except sqlite3.Error as error:
        print(f"Could not read the audit log: {error}")
        return 1
    print(format_table(events) if events else "No matching events.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
