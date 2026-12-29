# VulnSession

A local learning project based on exploring logistics APIs and security (with fake data).

## Shipment API

This API creates, looks up, and updates fake shipments in a local SQLite database. It has no
authentication or authorization yet; do not use it with real data or expose it
to the internet.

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

The database contains example employee and owner records for each company.
They cannot sign in yet, and their roles do not restrict access. Until login is
implemented, shipments created through the API are also unassigned. The API
responses do not yet include ownership information.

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

Choose an operation, then enter a four-digit shipment number. For example, view
`1001`, create `1003` with a destination, or update `1003` to `in_transit`.
New shipments start with status `preparing`. The allowed statuses are
`preparing`, `in_transit`, and `delivered`; this example does not enforce an
order between them. Destinations must be 1 to 100 printable characters.

The client sends an HTTP request to the API and prints its response. Try `9999`
for a valid-looking but unknown shipment.

You can also request a shipment directly:

```sh
curl -i http://127.0.0.1:5000/shipments/SHP-1001
```

For example, to create and update a shipment directly:

```sh
curl -i -X POST http://127.0.0.1:5000/shipments \
  -H 'Content-Type: application/json' \
  -d '{"shipment_id":"SHP-1003","destination":"Singapore"}'

curl -i -X PATCH http://127.0.0.1:5000/shipments/SHP-1003 \
  -H 'Content-Type: application/json' \
  -d '{"status":"in_transit"}'
```

Creating an existing ID returns 409. Invalid fields or values return 400, an
unknown shipment returns 404, and a missing JSON content type returns 415.

Press Ctrl+C in the server terminal to stop it.

To run the API and client tests with the virtual environment active:

```sh
python -m unittest
```
