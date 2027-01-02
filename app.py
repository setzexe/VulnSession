import hashlib
import math
import re
import secrets 
import sqlite3
import time
from contextlib import closing
from functools import wraps 
from pathlib import Path
from flask import Flask, g, jsonify, make_response, request
from werkzeug.exceptions import BadRequest 
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__)
app.config["DATABASE"] = Path(__file__).resolve().with_name("shipments.db")
STATUSES = {"preparing", "in_transit", "delivered"} 
SESSION_COOKIE = "lab_session"
SESSION_TIME_SECONDS = 8 * 60 * 60 
LOGIN_FAILURE_LIMIT = 5
LOGIN_WINDOW_SECONDS = 5 * 60
LOGIN_COOLDOWN_SECONDS = 5 * 60
FAKE_PASSWORD_HASH = generate_password_hash(secrets.token_urlsafe(32)) 

def valid_shipment_id(shipment_id):
    return isinstance(shipment_id, str) and re.fullmatch(r"SHP-[0-9]{4}", shipment_id) is not None

def connect_database():
    database_uri = Path(app.config["DATABASE"]).resolve().as_uri() + "?mode=rw"
    connection = sqlite3.connect(database_uri, uri=True)
    connection.execute("PRAGMA foreign_keys = ON")
    return connection 

def read_json_object():
    if not request.is_json:
        return None, ({"error": "Content-Type must be application/json."}, 415)
    try:
        data = request.get_json()
    except BadRequest:
        return None, ({"error": "Invalid JSON."}, 400)
    if not isinstance(data, dict):
        return None, ({"error": "The JSON body must be an dictionary object; not an array or other type."}, 400)
    return data, None

def session_hash(token):
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        return None
    return hashlib.sha256(token.encode("ascii")).hexdigest()

def insert_audit_event(connection, action, outcome, actor=None, claimed_username=None, shipment_id=None, status_after=None, reason=None):
    connection.execute(
        """
        INSERT INTO audit_events (
            action, outcome, actor_user_id, actor_username, actor_company_id,
            claimed_username, shipment_id, status_after, reason
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            action, outcome,
            actor["user_id"] if actor is not None else None,
            actor["username"] if actor is not None else None,
            actor["company_id"] if actor is not None else None,
            claimed_username, shipment_id, status_after, reason,
        ),
    )

def audit_request(action):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            response = make_response(view(*args, **kwargs))
            if not getattr(g, "audit_recorded", False):
                status = response.status_code
                if 200 <= status < 300:
                    outcome, reason = "success", None
                elif status == 401:
                    outcome = "denied"
                    reason = "invalid_credentials" if action == "login" else "authentication_required"
                elif status == 403:
                    outcome, reason = "denied", "role_forbidden"
                elif status == 404:
                    outcome, reason = "unavailable", "not_found_or_inaccessible"
                elif status == 409:
                    outcome, reason = "failed", "already_exists"
                else:
                    outcome, reason = "failed", "invalid_request"

                shipment_id = kwargs.get("shipment_id", getattr(g, "audit_shipment_id", None))
                if not valid_shipment_id(shipment_id):
                    shipment_id = None
                with closing(connect_database()) as connection, connection:
                    insert_audit_event(
                        connection, action, outcome, actor=getattr(g, "user", None),
                        claimed_username=getattr(g, "audit_claimed_username", None),
                        shipment_id=shipment_id, reason=reason,
                    )
            return response
        return wrapped
    return decorator

def login_required(view):
    @wraps(view) 
    def wrapped(*args, **kwargs):
        token_hash = session_hash(request.cookies.get(SESSION_COOKIE))
        if token_hash is None:
            return {"error": "Please sign in."}, 401
        with closing(connect_database()) as connection:
            connection.row_factory = sqlite3.Row
            user = connection.execute(
                """
                SELECT users.user_id, users.username, users.company_id, users.role
                FROM sessions JOIN users ON sessions.user_id = users.user_id
                WHERE sessions.session_hash = ? AND sessions.expires_at > ?
                """,
                (token_hash, int(time.time())), 
            ).fetchone()
        if user is None:
            return {"error": "Please sign in."}, 401
        g.user = user
        return view(*args, **kwargs)
    return wrapped

@app.post("/login")
@audit_request("login")
def login():
    data, error = read_json_object()
    if error is not None:
        return error
    if set(data) != {"username", "password"}:
        return {"error": "Provide username and password only."}, 400
    username, password = data["username"], data["password"]
    if not isinstance(username, str) or not 1 <= len(username) <= 64 or not username.isprintable():
        return {"error": "Invalid username or password."}, 401
    with closing(connect_database()) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.row_factory = sqlite3.Row
        now = time.time() # I want a burger hehe with some fries on the side. Extra cheese. Extra please. And a cola make it ice cold. 
        connection.execute("DELETE FROM login_failures WHERE failed_at < ?", (now - LOGIN_WINDOW_SECONDS,))
        connection.execute("DELETE FROM login_lockouts WHERE blocked_until <= ?", (now,))
        user = connection.execute(
            "SELECT user_id, username, company_id, role, password_hash FROM users WHERE username = ?",
            (username,),
        ).fetchone()
        if user is not None:
            g.audit_claimed_username = user["username"]
        lockout = connection.execute(
            "SELECT blocked_until FROM login_lockouts WHERE username = ?", (username,)
        ).fetchone()
        if lockout is not None:
            insert_audit_event(connection, "login", "denied", claimed_username=g.get("audit_claimed_username"), reason="rate_limited")
            g.audit_recorded = True
            return {"error": "Too many login attempts. Try again later."}, 429, {
                "Retry-After": str(math.ceil(lockout["blocked_until"] - now))
            }

        stored_hash = user["password_hash"] if user is not None and user["password_hash"] else FAKE_PASSWORD_HASH
        password_valid = (isinstance(password, str) and 1 <= len(password) <= 1024 and password.isprintable())
        password_matches = password_valid and check_password_hash(stored_hash, password)
        if user is None or user["password_hash"] is None or not password_matches:
            connection.execute(
                "INSERT INTO login_failures (username, failed_at) VALUES (?, ?)", (username, now)
            )
            count = connection.execute(
                "SELECT COUNT(*) FROM login_failures WHERE username = ?", (username,)
            ).fetchone()[0]
            if count >= LOGIN_FAILURE_LIMIT:
                connection.execute(
                    "INSERT INTO login_lockouts (username, blocked_until) VALUES (?, ?)",
                    (username, now + LOGIN_COOLDOWN_SECONDS),
                )
                connection.execute("DELETE FROM login_failures WHERE username = ?", (username,))
            insert_audit_event(connection, "login", "denied",
                claimed_username=g.get("audit_claimed_username"),
                reason="invalid_credentials" if user is not None else "unknown_username")
            g.audit_recorded = True
            return {"error": "Invalid username or password."}, 401

        connection.execute("DELETE FROM login_failures WHERE username = ?", (username,))
        token = secrets.token_urlsafe(32)
        token_hash = session_hash(token)
        now = int(now)
        old_hash = session_hash(request.cookies.get(SESSION_COOKIE))
        connection.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
        if old_hash is not None:
            connection.execute("DELETE FROM sessions WHERE session_hash = ?", (old_hash,))
        result = connection.execute(
            """
            INSERT INTO sessions (session_hash, user_id, expires_at)
            SELECT ?, user_id, ? FROM users WHERE user_id = ? AND password_hash = ?
            """,
            (token_hash, now + SESSION_TIME_SECONDS, user["user_id"], user["password_hash"]),
        )
        if result.rowcount == 0:
            return {"error": "Invalid username or password."}, 401
        insert_audit_event(connection, "login", "success", actor=user)

    g.audit_recorded = True
    response = jsonify({"message": "Signed in.", "username": user["username"], "role": user["role"]})
    response.set_cookie(SESSION_COOKIE, token, max_age=SESSION_TIME_SECONDS, httponly=True, samesite="Strict")
    return response

@app.post("/logout")
def logout():
    token_hash = session_hash(request.cookies.get(SESSION_COOKIE))
    if token_hash is not None:
        with closing(connect_database()) as connection, connection:
            connection.execute("DELETE FROM sessions WHERE session_hash = ?", (token_hash,))
    response = jsonify({"message": "Signed out."})
    response.delete_cookie(SESSION_COOKIE, httponly=True, samesite="Strict")
    return response

@app.get("/shipments/<shipment_id>")
@audit_request("shipment.view")
@login_required
def get_shipment(shipment_id):
    if not valid_shipment_id(shipment_id):
        return {"error": "Shipment ID must look like SHP-1001."}, 400

    with closing(connect_database()) as connection:
        connection.row_factory = sqlite3.Row
        shipment = connection.execute(
            "SELECT shipment_id, status, destination FROM shipments WHERE shipment_id = ? AND company_id = ?",
            (shipment_id, g.user["company_id"]),
        ).fetchone()

    if shipment is None:
        return {"error": "This shipment was not found."}, 404

    return dict(shipment)

@app.post("/shipments")
@audit_request("shipment.create")
@login_required
def create_shipment():
    if g.user["role"] != "owner":
        return {"error": "Only owners can create shipments."}, 403
    data, error = read_json_object()
    if error is not None:
        return error
    if set(data) != {"shipment_id", "destination"}:
        return {"error": "Provide shipment_id and destination only."}, 400

    shipment_id = data["shipment_id"]
    destination = data["destination"]
    if not valid_shipment_id(shipment_id):
        return {"error": "Shipment ID must look like SHP-1001."}, 400
    g.audit_shipment_id = shipment_id
    if (not isinstance(destination, str) or not 1 <= len(destination.strip()) <= 100 or not destination.strip().isprintable()):
        return {"error": "Destination must be 1 to 100 printable characters."}, 400
    destination = destination.strip()

    with closing(connect_database()) as connection, connection:
        result = connection.execute(
            """
            INSERT INTO shipments (shipment_id, status, destination, company_id)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(company_id, shipment_id) DO NOTHING
            """,
            (shipment_id, "preparing", destination, g.user["company_id"]),
        )
        if result.rowcount == 0:
            return {"error": "This shipment already exists."}, 409
        insert_audit_event(connection, "shipment.create", "success",
                           actor=g.user, shipment_id=shipment_id, status_after="preparing")

    g.audit_recorded = True
    return {"shipment_id": shipment_id, "status": "preparing", "destination": destination}, 201

@app.patch("/shipments/<shipment_id>")
@audit_request("shipment.update")
@login_required
def update_shipment(shipment_id):
    if g.user["role"] != "owner":
        return {"error": "Only owners can update shipments."}, 403
    if not valid_shipment_id(shipment_id):
        return {"error": "Shipment ID must look like SHP-1001."}, 400
    data, error = read_json_object()
    if error is not None:
        return error
    if set(data) != {"status"}:
        return {"error": "Only provide the status."}, 400

    status = data["status"]
    if not isinstance(status, str) or status not in STATUSES:
        return {"error": "Status must be preparing, in_transit, or delivered."}, 400

    with closing(connect_database()) as connection, connection:
        result = connection.execute(
            "UPDATE shipments SET status = ? WHERE shipment_id = ? AND company_id = ?",
            (status, shipment_id, g.user["company_id"]),
        )
        if result.rowcount == 0:
            return {"error": "This shipment was not found."}, 404
        insert_audit_event(connection, "shipment.update", "success",
                           actor=g.user, shipment_id=shipment_id, status_after=status)

    g.audit_recorded = True
    return {"shipment_id": shipment_id, "status": status}

if __name__ == "__main__":
    app.run()
