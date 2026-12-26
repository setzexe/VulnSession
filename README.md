# VulnSession

A local learning project based on exploring logistics APIs and security (with fake data).

## Shipment API

This first step returns two hard-coded example shipments. It has no database,
authentication, or authorization yet; do not use it with real data or expose it
to the internet.

Create a virtual environment and install Flask:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Start the local server:

```sh
python app.py
```

In another terminal, start the client:

```sh
python3 client.py
```

Enter `1001` or `1002` when prompted. The client sends an HTTP request to the
API and prints its response. Try `9999` for a valid-looking but unknown shipment.

You can also request a shipment directly:

```sh
curl -i http://127.0.0.1:5000/shipments/SHP-1001
```

Press Ctrl+C in the server terminal to stop it.

To run the API tests with the virtual environment active:

```sh
python -m unittest test_app
```
