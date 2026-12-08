
import asyncio
import json
import logging
import os
import random

from datetime import datetime, timezone
from pathlib import Path

import aiohttp


CONFIG_PATH = Path(__file__).with_name("config.json")

API_URL = os.getenv("SENSOR_API_URL")
API_KEY = os.getenv("SENSOR_API_KEY")
DURATION = float(os.getenv("DURATION_SECONDS", "300"))

MAX_PENDING_PER_SENSOR = 20

stats = {}


def load_config():   #зчит конфігурацію
    with open(CONFIG_PATH, encoding="utf-8-sig") as file:
        config = json.load(file)

    for sensor in config["sensors"]:
        interval = sensor["interval_ms"]

        if not 20 <= interval <= 100:
            raise ValueError(
                "Sensor interval must be between 20 and 100 ms"
            )

    return config


def generate_measurement(sensor):    #генеруєєм вимірювання
    return {
        "sensor_id": sensor["sensor_id"],
        "sensor_type": sensor["sensor_type"],
        "value": round(
            random.uniform(
                sensor["min_value"],
                sensor["max_value"]
            ),
            2
        ),
        "unit": sensor["unit"],
        "location": sensor["location"],
        "measured_at": datetime.now(timezone.utc)
        .isoformat(timespec="microseconds")
        .replace("+00:00", "Z")
    }


async def send_measurement(session, sensor):
    sensor_id = sensor["sensor_id"]
    measurement = generate_measurement(sensor)

    stats[sensor_id]["attempted"] += 1

    try:
        async with session.post(
            API_URL,
            json=measurement,
            headers={"x-api-key": API_KEY}
        ) as response:

            body = await response.text()

            if response.status == 202:
                stats[sensor_id]["sent"] += 1
            else:
                stats[sensor_id]["errors"] += 1

                if stats[sensor_id]["errors"] <= 5:
                    logging.error(
                        "%s: HTTP %s - %s",
                        sensor_id,
                        response.status,
                        body
                    )

    except (aiohttp.ClientError, asyncio.TimeoutError) as error:
        stats[sensor_id]["errors"] += 1

        if stats[sensor_id]["errors"] <= 5:
            logging.error("%s: %s", sensor_id, error)


async def run_sensor(session, sensor, end_time):
    interval = sensor["interval_ms"] / 1000

    loop = asyncio.get_running_loop()
    next_send = loop.time()

    pending = set()

    while loop.time() < end_time:

        await asyncio.sleep(
            max(0, next_send - loop.time())
        )

        if loop.time() >= end_time:
            break

        pending = {
            task for task in pending
            if not task.done()
        }

        if len(pending) >= MAX_PENDING_PER_SENSOR:
            await asyncio.wait(
                pending,
                return_when=asyncio.FIRST_COMPLETED
            )

            if loop.time() >= end_time:
                break

            pending = {
                task for task in pending
                if not task.done()
            }

        task = asyncio.create_task(
            send_measurement(session, sensor)
        )

        pending.add(task)

        next_send = max(
            next_send + interval,
            loop.time() + interval
        )

    await asyncio.gather(*pending)   #чекаєм заверш всіх запитів


def print_statistics():
    attempted = sum(
        item["attempted"] for item in stats.values()
    )

    sent = sum(
        item["sent"] for item in stats.values()
    )

    errors = sum(
        item["errors"] for item in stats.values()
    )

    logging.info(
        "TOTAL | Attempted: %d | Sent: %d | Errors: %d",
        attempted,
        sent,
        errors
    )


async def report_statistics():
    while True:
        await asyncio.sleep(5)
        print_statistics()


async def main():
    if not API_URL or not API_KEY:
        raise ValueError(
            "SENSOR_API_URL and SENSOR_API_KEY must be set"
        )

    if DURATION <= 0:
        raise ValueError("DURATION_SECONDS must be positive")

    config = load_config()

    for sensor in config["sensors"]:
        stats[sensor["sensor_id"]] = {
            "attempted": 0,
            "sent": 0,
            "errors": 0
        }

    logging.info("Starting IoT sensor emulator")
    logging.info("Endpoint: %s", API_URL)
    logging.info("Duration: %s seconds", DURATION)

    timeout = aiohttp.ClientTimeout(total=10)

    async with aiohttp.ClientSession(
        timeout=timeout
    ) as session:

        end_time = (
            asyncio.get_running_loop().time()
            + DURATION
        )

        reporter = asyncio.create_task(
            report_statistics()
        )

        try:
            await asyncio.gather(
                *[
                    run_sensor(session, sensor, end_time)   #запускаєм всі 3 датчики
                    for sensor in config["sensors"]
                ]
            )
        finally:
            reporter.cancel()
            await asyncio.gather(
                reporter,
                return_exceptions=True
            )

    logging.info("Emulation completed")

    for sensor_id, result in stats.items():
        logging.info(
            "%s | Attempted: %d | Sent: %d | Errors: %d",
            sensor_id,
            result["attempted"],
            result["sent"],
            result["errors"]
        )

    print_statistics()


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s"
    )

    asyncio.run(main())
