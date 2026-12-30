import getpass 
import json
import re
import sys
from http.cookiejar import CookieJar 
from urllib.error import HTTPError, URLError
from urllib.request import HTTPCookieProcessor, Request, build_opener

BASE_URL = "http://127.0.0.1:5000"

def send_request(opener, method, path, body=None):
    headers = {}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = Request(BASE_URL + path, data=data, headers=headers, method=method)

    try:
        with opener.open(request, timeout=5) as response:
            print(f"HTTP {response.status}")
            print(response.read().decode("utf-8"))
    except HTTPError as error:
        with error:
            print(f"HTTP {error.code}: {error.read().decode('utf-8')}", file=sys.stderr)
        return False
    except (URLError, TimeoutError) as error:
        print(f"Could not reach the API; the server might not be running. {error}", file=sys.stderr)
        return False
    return True

def main():
    opener = build_opener(HTTPCookieProcessor(CookieJar()))
    username = input("Username: ").strip()
    password = getpass.getpass("Password: ")
    if not send_request(opener, "POST", "/login", {"username": username, "password": password}):
        return 1
    try:
        while True:
            print("1. View a shipment")
            print("2. Create a shipment")
            print("3. Update a shipment's status")
            print("4. Sign out")
            choice = input("Choose 1, 2, 3, or 4: ").strip()
            if choice == "4":
                print("Signing out...")
                break
            if choice not in {"1", "2", "3"}:
                print("Please choose 1, 2, 3, or 4.", file=sys.stderr)
                continue

            number = input("Enter a four-digit shipment number (e.g. 1001): ").strip()
            if not re.fullmatch(r"[0-9]{4}", number):
                print("Please enter exactly four digits, such as 1001.", file=sys.stderr)
                continue

            shipment_id = f"SHP-{number}"
            if choice == "2":
                destination = input("Enter the destination: ").strip()
                send_request(opener, "POST", "/shipments",
                             {"shipment_id": shipment_id, "destination": destination})
            elif choice == "3":
                status = input("Enter status (preparing, in_transit, delivered): ").strip()
                send_request(opener, "PATCH", f"/shipments/{shipment_id}", {"status": status})
            else:
                send_request(opener, "GET", f"/shipments/{shipment_id}")
    except (EOFError, KeyboardInterrupt):
        print("\nSigning out.")

    return 0 if send_request(opener, "POST", "/logout") else 1

if __name__ == "__main__":
    sys.exit(main())
