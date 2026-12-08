import asyncio
import logging
import os
import random
import struct
import time
import zlib
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

import aiohttp
from yarl import URL

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

logger = logging.getLogger("camera")


def png():    #генер зобр
    w, h = 160, 120
    shift = random.randrange(256)

    pixels = b"".join(  #генер пікселі
        b"\0" + b"".join(
            bytes(((x + shift) % 256, y * 2, (x + y) % 256))
            for x in range(w)
        )
        for y in range(h)
    )

    def chunk(kind, content):
        return (
            struct.pack("!I", len(content))
            + kind
            + content
            + struct.pack("!I", zlib.crc32(kind + content))
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack("!2I5B", w, h, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(pixels))
        + chunk(b"IEND", b"")
    )


async def capture(session, endpoint, api_key):
    image = png()

    measured_at = datetime.now(timezone.utc).isoformat(
        timespec="microseconds"
    ).replace("+00:00", "Z")

    headers = {"x-api-key": api_key}
    upload_endpoint = endpoint.rsplit("/", 1)[0] + "/camera/upload"

    #отримання підписаного URL
    async with session.post(
        upload_endpoint,
        headers=headers,
        json={
            "sensor_id": "camera-001",
            "size": len(image)
        }
    ) as response:
        if response.status != 200:
            raise RuntimeError(
                f"Upload API HTTP {response.status}"
            )

        info = await response.json()

    async with session.put(       #завантаж зображення в S3
        URL(info["upload_url"], encoded=True),
        data=image,
        headers=info["headers"],
        allow_redirects=False
    ) as response:
        if not 200 <= response.status < 300:
            try:
                error = ET.fromstring(await response.text())
                error_code = error.findtext("Code") or "Unknown error"
            except ET.ParseError:
                error_code = "Unknown error"

            raise RuntimeError(
                f"S3 HTTP {response.status}: {error_code}"
            )

        await response.read()

    payload = {       #надсил метаданих зобр
        "sensor_id": "camera-001",
        "sensor_type": "camera",
        "value": len(image),
        "unit": "B",
        "location": {
            "lat": 49.8397,
            "lon": 24.0297
        },
        "measured_at": measured_at,
        "object_key": info["object_key"]
    }

    async with session.post(
        endpoint,
        headers=headers,
        json=payload
    ) as response:
        if response.status != 202:
            raise RuntimeError(
                f"Metadata HTTP {response.status}"
            )

        result = await response.json()

    logger.info(
        "camera-001 uploaded %s bytes; message=%s",
        len(image),
        result["message_id"]
    )


async def main():
    endpoint = os.environ["SENSOR_API_URL"]
    api_key = os.environ["SENSOR_API_KEY"]

    duration = float(os.getenv("DURATION_SECONDS", "300"))
    interval = float(os.getenv("CAMERA_INTERVAL_SECONDS", "20"))

    if not 10 <= interval <= 30 or duration <= 0:
        raise ValueError(
            "Camera interval must be 10-30 seconds; "
            "duration must be positive"
        )

    start = time.monotonic()
    sent = 0
    errors = 0

    timeout = aiohttp.ClientTimeout(total=10)

    async with aiohttp.ClientSession(timeout=timeout) as session:
        while time.monotonic() - start < duration:
            tick = time.monotonic()

            try:
                await capture(session, endpoint, api_key)
                sent += 1

            except Exception as exc:
                errors += 1

                if isinstance(exc, RuntimeError):
                    logger.error(
                        "camera-001 capture failed: %s",
                        str(exc)
                    )
                else:
                    logger.error(
                        "camera-001 capture failed: %s %s",
                        type(exc).__name__,
                        getattr(exc, "status", "")
                    )

            delay = min(
                interval - (time.monotonic() - tick),
                duration - (time.monotonic() - start)
            )

            if delay > 0:
                await asyncio.sleep(delay)

    logger.info(
        "CAMERA TOTAL | Sent: %s | Errors: %s",
        sent,
        errors
    )


if __name__ == "__main__":
    asyncio.run(main())