import re
import sys
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

def main():
    number = input("Enter a four-digit shipment number (e.g. 1001): ").strip()
    if not re.fullmatch(r"[0-9]{4}", number):
        print("Please enter exactly four digits, such as 1001.", file=sys.stderr)
        return 1

    url = f"http://127.0.0.1:5000/shipments/SHP-{number}"

    try:
        with urlopen(url, timeout=5) as response:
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
