
import os
import uuid

from aiohttp import web


API_KEY = os.getenv("SENSOR_API_KEY", "local-test-key")

received = 0

REQUIRED_FIELDS = {
    "sensor_id",
    "sensor_type",
    "value",
    "unit",
    "location",
    "measured_at"
}


async def receive(request):
    global received

    if request.headers.get("x-api-key") != API_KEY:
        return web.json_response(
            {"error": "Invalid API key"},
            status=403
        )

    try:
        data = await request.json()
    except Exception:
        return web.json_response(
            {"error": "Invalid JSON"},
            status=400
        )

    if (
        not isinstance(data, dict)
        or not REQUIRED_FIELDS.issubset(data)
    ):
        return web.json_response(
            {"error": "Missing required fields"},
            status=400
        )

    received += 1

    if received == 1:
        print("First measurement:", data)

    if received % 100 == 0:
        print(f"Received messages: {received}")

    return web.json_response(
        {"message_id": str(uuid.uuid4())},
        status=202
    )


app = web.Application()
app.router.add_post("/measurements", receive)

if __name__ == "__main__":
    web.run_app(
        app,
        host="127.0.0.1",
        port=8080,
        access_log=None
    )
