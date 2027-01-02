import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from init_db import DATABASE

WINDOW = timedelta(minutes=5)
FAILED_LOGIN_LIMIT = 5
BLOCKED_REQUEST_LIMIT = 3

def read_log(database_path):
    with closing(sqlite3.connect(f"{database_path.as_uri()}?mode=ro", uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        return connection.execute(
            """
            SELECT event_id, occurred_at, action, outcome, actor_username, claimed_username, reason
            FROM audit_events
            ORDER BY occurred_at, event_id
            """
        ).fetchall()

def event_time(event):
    return datetime.fromisoformat(event["occurred_at"].replace("Z", "+00:00"))

def find_bursts(events, limit):
    bursts = []
    start = 0
    for end, event in enumerate(events):
        while event_time(event) - event_time(events[start]) > WINDOW:
            start += 1
        if end - start + 1 < limit:
            continue
        if bursts and start <= bursts[-1][1]:
            bursts[-1][1] = end
        else:
            bursts.append([start, end])
    return [events[first:last + 1] for first, last in bursts]

def find_alerts(events):
    failed_logins = {}
    blocked_requests = {}
    for event in events:
        if event["action"] == "login":
            if (event["outcome"] == "denied" and event["reason"] == "invalid_credentials" and event["claimed_username"] is not None):
                failed_logins.setdefault(event["claimed_username"], []).append(event)
        elif event["outcome"] in ("denied", "unavailable") and event["actor_username"] is not None:
            blocked_requests.setdefault(event["actor_username"], []).append(event)

    rules = (
        ("Repeated failed logins", failed_logins, FAILED_LOGIN_LIMIT),
        ("Repeated blocked requests", blocked_requests, BLOCKED_REQUEST_LIMIT),
    )
    return [
        (rule, user, burst)
        for rule, events_by_user, limit in rules
        for user, user_events in events_by_user.items()
        for burst in find_bursts(user_events, limit)
    ]

def format_alert(rule, user, events):
    event_ids = ", ".join(str(event["event_id"]) for event in events)
    return (
        f"ALERT: {rule}\n"
        f"  User:       {user}\n"
        f"  Count:      {len(events)}\n"
        f"  Time (UTC): {events[0]['occurred_at']} to {events[-1]['occurred_at']}\n"
        f"  Event IDs:  {event_ids}"
    )

def main():
    try:
        alerts = find_alerts(read_log(DATABASE))
    except sqlite3.Error as error:
        print(f"Could not read the audit log: {error}")
        return 1
    print("\n\n".join(format_alert(*alert) for alert in alerts) if alerts else "No alerts.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
