VERSION = "v1"
ORDERS = {"42": {"id": 42, "status": "created"}}


def lookup(key):
    order = ORDERS.get(key)
    return 200, {"id": order["id"], "status": order["status"]}
