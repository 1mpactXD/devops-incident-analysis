VERSION = "v2"
ORDERS = {"42": {"id": 42, "status": "created"}}


def lookup(key):
    order = ORDERS.get(key)
    if order is None:
        return 404, {"error": "order_not_found"}
    return 200, {"id": order["id"], "status": order["status"]}
