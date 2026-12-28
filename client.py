import json
import re
import sys
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

def main():
    print("1. View a shipment")
    print("2. Create a shipment")
    print("3. Update a shipment's status")
    choice = input("Choose 1, 2, or 3: ").strip()
    if choice not in {"1","2","3"}:
        print("Please choose 1, 2, or 3.", file=sys.stderr)
        return 1

    number = input("Enter a four-digit shipment number (e.g. 1001): ").strip()
    if not re.fullmatch(r"[0-9]{4}", number):
        print("Please enter exactly four digit (such as 1001).", file=sys.stderr)
        return 1

    shipment_id = f"SHP-{number}"
    url = f"http://127.0.0.1:5000/shipments/{shipment_id}"
    if choice == "2":
        destination = input("Enter the destination: ").strip()
        url = "http://127.0.0.1:5000/shipments"
        body = {"shipment_id": shipment_id, "destination": destination}
        request = Request(url, data=json.dumps(body).encode("utf-8"), headers={"Content-Type": "application/json"}, method="POST")
    elif choice == "3":
        status = input("Enter status (preparing, in_transit, delivered): ").strip()
        body = {"status": status}
        request = Request(url, data=json.dumps(body).encode("utf-8"), headers={"Content-Type": "application/json"}, method="PATCH")
    else:
        request = Request(url, method="GET")

    try:
        with urlopen(request, timeout=5) as response:
            print(f"HTTP {response.status}")
            print(response.read().decode("utf-8"))
    except HTTPError as error:
        print(f"HTTP {error.code}: {error.read().decode('utf-8')}", file=sys.stderr)
        return 1
    except (URLError, TimeoutError) as error:
        print(f"Could not reach the API; the server might not be running. {error}", file=sys.stderr)
        return 1

    return 0

if __name__ == "__main__":
    sys.exit(main())
