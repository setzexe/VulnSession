# VulnSession

A local learning project based on exploring logistics APIs and security (with fake data).

## Shipment API

This local learning API creates, looks up, and updates fake shipments in SQLite.
It is not production-ready: it uses local HTTP and does not include a full
CSRF defense. Do not use real credentials or data, or expose it to the internet.

Create a virtual environment and install Flask:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Create or update the database and add example companies, users, and shipments:

```sh
python init_db.py
```

This creates `shipments.db` beside the code. For an existing database, it adds
company ownership without replacing shipment details: `SHP-1001` is assigned to
Southeast Asia Snack Market and `SHP-1002` to Exotic BLVD. Other existing
shipments remain unassigned. Running the script again preserves existing data
and only adds missing examples. SQLite is included with Python; it does not
require a separate database server.

The database contains an example employee and owner for each company. New users
start without passwords and cannot sign in until a password is set locally.
Passwords are stored as hashes, not readable text.

Set a password for a fake user (repeat with another username as needed):

```sh
python set_password.py southeast_owner
python set_password.py exotic_employee
```

Choose a fake password of at least eight printable characters. Don't reuse a real
password. The prompts do not display what you type. Changing a password signs
that user out of existing sessions.

Owners can create, view, and update their own company's shipments. Employees
can view their own company's shipments. Shipments created by an owner are
assigned to that owner's company by the API. A shipment ID is unique within a
company: different companies can each have an `SHP-1002`, but the same company
cannot create that ID twice. Existing unassigned shipments are
preserved but inaccessible until assigned; no assignment tool exists yet.
Unauthorized or unassigned shipment lookups and updates return 404, like
unknown IDs.

To inspect the example users and shipment ownership with SQLite:

```sh
sqlite3 shipments.db "SELECT users.username, users.role, companies.name FROM users JOIN companies ON users.company_id = companies.company_id;"
sqlite3 shipments.db "SELECT shipments.shipment_id, COALESCE(companies.name, 'Unassigned') FROM shipments LEFT JOIN companies ON shipments.company_id = companies.company_id;"
```

Start the local server:

```sh
python app.py
```

In another terminal, start the client:

```sh
python3 client.py
```

Sign in using a username and the password you set. Choose an operation, then
enter a four-digit shipment number. For example, `southeast_owner` can view
`1001`, create `1003` with a destination, or update `1003` to `in_transit`.
Choose sign out when done.
New shipments start with status `preparing`. The allowed statuses are
`preparing`, `in_transit`, and `delivered`; this example does not enforce an
order between them. Destinations must be 1 to 100 printable characters.

The client sends HTTP requests and prints their responses. After login it keeps a
session cookie in memory; signing out invalidates the server-side session.
Sessions expire after eight hours. API calls without a valid session return 401.
Employees attempting to write receive 403. Creating an ID already used by the
same company returns 409, invalid fields return 400, and a missing JSON content
type returns 415.

Press Ctrl+C in the server terminal to stop it.

## Login rate limit

After five failed attempts for the same username within five minutes, further
attempts for that name receive HTTP 429 for five minutes, even with the correct
password. `Retry-After` gives the remaining cooldown in seconds. The fifth
failure itself returns 401. This applies to known and unknown usernames alike;
successful login clears that username's earlier failures.

The limit state is stored separately from the audit log in the local database,
so it survives a server restart. It temporarily stores the submitted username,
including unknown names; expired entries are removed during a later valid-format
login attempt. The audit log never stores unknown names. Someone can deliberately
lock out an account, and trying many different names is not limited by this rule.
This lab is not a substitute for production-grade rate limiting.

## Audit log

The local database records login attempts and shipment view, create, and update
requests in the `audit_events` table. Each event has a UTC timestamp, action,
outcome, and, where available, a verified actor and shipment ID. Successful
creates and updates also record the resulting status.

Failed logins have no verified actor. A claimed username is recorded only when
it matches an existing account; other claimed names are omitted. Passwords,
password hashes, session cookies, request bodies, and destinations are not
stored in the audit log. `unknown_username` means the name did not match an
account, not that the person was malicious. `rate_limited` records an attempt
refused during a cooldown; it does not mean the password was checked.

The outcome `unavailable` means a shipment was not found or was inaccessible;
the log does not claim which one happened. Invalid requests and duplicate IDs
are marked `failed`. A role or authentication rejection is marked `denied`.
Logout and offline password changes are not currently recorded.

To see the 20 newest events, newest first:

```sh
python view_audit.py
```

A username marked `(claimed)` was typed into a failed login and was not verified.
The `Actor company` column is the signed-in user's company, not necessarily
the owner of a shipment they unsuccessfully tried to access. It is blank when
the actor is not authenticated. A shipment filter may include events from
different companies that use the same shipment ID.

To investigate, filter by user, shipment, or outcome. Filters can be combined,
and show every match, oldest first:

```sh
python view_audit.py --user southeast_employee
python view_audit.py --shipment 1001
python view_audit.py --user southeast_employee --outcome denied
```

To check the log for suspicious patterns:

```sh
python detect.py
```

It alerts on 5 or more failed logins for one existing account, or 3 or more
`denied` or `unavailable` shipment requests by one signed-in user, within 5
minutes. It only reads the log and checks all history each time it runs. An alert
is a reason to investigate, not proof of an attack. It misses slow guessing,
guesses spread across accounts, unknown usernames, and requests made without
signing in. Attempts refused by the rate limit are not counted as failed
passwords, because their passwords were not checked.

Successful logins and shipment changes are saved in the same database
transaction as their audit events. If an event cannot be saved, the related
action fails instead of silently succeeding. This is a local learning log, not
tamper-proof storage or an automated detection system. Unexpected server errors
and failures to write the log may not produce an audit event; check the server
output for those errors.

To run the API and client tests with the virtual environment active:

```sh
python -m unittest
```
