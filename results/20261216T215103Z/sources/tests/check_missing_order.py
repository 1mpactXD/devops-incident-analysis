"""Regression check for the incident: missing order must return HTTP 404."""

import json
import os
import sys
import urllib.error
import urllib.request


BASE_URL = os.environ.get("API_URL", "http://127.0.0.1:18080")
URL = f"{BASE_URL}/api/orders/missing"


def main():
    request = urllib.request.Request(URL, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=2) as response:
            status = response.status
            body = response.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        status = error.code
        body = error.read().decode("utf-8")

    if status != 404:
        print(f"FAIL: expected HTTP 404, got {status}; body={body}")
        return 1

    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        print(f"FAIL: response is not JSON: {body}")
        return 1

    if payload.get("error") != "order_not_found":
        print(f"FAIL: expected error=order_not_found, got {payload}")
        return 1

    print("PASS: missing order returns HTTP 404 and order_not_found")
    return 0


if __name__ == "__main__":
    sys.exit(main())
