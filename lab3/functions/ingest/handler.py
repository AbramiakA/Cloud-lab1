import base64
import hmac
import json
import logging
import math
import os
import re
import uuid
from datetime import datetime, timedelta

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

logger = logging.getLogger()
logger.setLevel(logging.INFO)

region = os.environ["AWS_REGION"]

sqs = boto3.client("sqs")

s3 = boto3.client(
    "s3",
    region_name=region,
    endpoint_url=f"https://s3.{region}.amazonaws.com",
    config=Config(
        signature_version="s3v4",
        s3={"addressing_style": "virtual"}
    )
)

TYPES = {"temperature", "humidity", "light", "camera"}

REQUIRED = {
    "sensor_id",
    "sensor_type",
    "value",
    "unit",
    "location",
    "measured_at"
}

MAX_IMAGE = 1024 * 1024


def response(status, body):   #формув http відпов
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json; charset=utf-8"
        },
        "body": json.dumps(
            body,
            ensure_ascii=True,
            allow_nan=False
        )
    }


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def camera_id(value):
    return (
        isinstance(value, str)
        and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value) is not None
    )


def camera_key(sensor_id, key):
    return (
        camera_id(sensor_id)
        and isinstance(key, str)
        and re.fullmatch(
            r"camera/" + re.escape(sensor_id) + r"/[0-9a-f]{32}\.png",
            key
        ) is not None
    )


def validate(data):
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object")

    missing = REQUIRED - data.keys()

    if missing:
        raise ValueError(
            "Missing fields: " + ", ".join(sorted(missing))
        )

    if (
        not isinstance(data["sensor_id"], str)
        or not data["sensor_id"].strip()
        or len(data["sensor_id"]) > 128
    ):
        raise ValueError("Invalid sensor_id")

    if (
        not isinstance(data["sensor_type"], str)
        or data["sensor_type"] not in TYPES
    ):
        raise ValueError("Unsupported sensor_type")

    if not number(data["value"]):
        raise ValueError("Invalid value")

    if (
        not isinstance(data["unit"], str)
        or not data["unit"].strip()
        or len(data["unit"]) > 32
    ):
        raise ValueError("Invalid unit")

    loc = data["location"]

    if (
        not isinstance(loc, dict)
        or not number(loc.get("lat"))
        or not number(loc.get("lon"))
    ):
        raise ValueError("Invalid location")

    if not (
        -90 <= loc["lat"] <= 90
        and -180 <= loc["lon"] <= 180
    ):
        raise ValueError("Invalid coordinates")

    ts = data["measured_at"]

    if (
        not isinstance(ts, str)
        or datetime.fromisoformat(
            ts.replace("Z", "+00:00")
        ).utcoffset() != timedelta(0)
    ):
        raise ValueError("Measurement time must be in UTC")

    if data["sensor_type"] == "camera":

        if not camera_key(
            data["sensor_id"],
            data.get("object_key")
        ):
            raise ValueError("Invalid camera object_key")

        if (
            data["unit"] != "B"
            or type(data["value"]) is not int
            or not 1 <= data["value"] <= MAX_IMAGE
        ):
            raise ValueError("Invalid image size")

        try:
            obj = s3.head_object(
                Bucket=os.environ["CAMERA_BUCKET"],
                Key=data["object_key"]
            )

        except ClientError as exc:
            if exc.response["Error"]["Code"] in (
                "404",
                "403",
                "NoSuchKey",
                "NotFound",
                "AccessDenied"
            ):
                raise ValueError(
                    "Image is not available in S3"
                ) from exc

            raise

        if (
            obj["ContentLength"] != data["value"]
            or obj.get("ContentType") != "image/png"
        ):
            raise ValueError(
                "Uploaded image does not match metadata"
            )


def upload_url(data):
    if (
        not isinstance(data, dict)
        or not camera_id(data.get("sensor_id"))
    ):
        raise ValueError("Invalid camera sensor_id")

    size = data.get("size")

    if type(size) is not int or not 1 <= size <= MAX_IMAGE:
        raise ValueError(
            "Image size must be between 1 and 1048576 bytes"
        )

    key = f"camera/{data['sensor_id']}/{uuid.uuid4().hex}.png"

    headers = {
        "Content-Type": "image/png",
        "Content-Length": str(size),
        "If-None-Match": "*"
    }

    url = s3.generate_presigned_url(
        "put_object",
        Params={
            "Bucket": os.environ["CAMERA_BUCKET"],
            "Key": key,
            "ContentType": "image/png",
            "ContentLength": size,
            "IfNoneMatch": "*"
        },
        ExpiresIn=120
    )

    return response(200, {
        "upload_url": url,
        "object_key": key,
        "headers": headers,
        "expires_in": 120
    })


def lambda_handler(event, context):
    headers = {
        k.lower(): v
        for k, v in (event.get("headers") or {}).items()
    }

    key = headers.get("x-api-key") or ""

    if not hmac.compare_digest(
        key.encode("utf-8"),
        os.environ["API_KEY"].encode("utf-8")
    ):
        return response(403, {
            "error": "Invalid API key"
        })

    try:
        body = event.get("body") or ""

        if event.get("isBase64Encoded"):
            body = base64.b64decode(
                body,
                validate=True
            ).decode("utf-8")

        data = json.loads(body)

        if (
            event.get("routeKey") == "POST /camera/upload"
            or event.get("rawPath") == "/camera/upload"
        ):
            return upload_url(data)

        validate(data)

        result = sqs.send_message(  #надсил повідомлення в чергу
            QueueUrl=os.environ["QUEUE_URL"],
            MessageBody=json.dumps(
                data,
                ensure_ascii=True,
                allow_nan=False
            )
        )

        logger.info(
            "Accepted sensor=%s message=%s",
            data["sensor_id"],
            result["MessageId"]
        )

        return response(202, {
            "message_id": result["MessageId"]
        })

    except (ValueError, TypeError, OverflowError) as exc:
        return response(400, {
            "error": str(exc)
        })

    except Exception:
        logger.exception("Ingest failed")

        return response(500, {
            "error": "Internal service error"
        })