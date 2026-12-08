import json
import os

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from database import format_time

region = os.environ["AWS_REGION"]

client = boto3.client(
    "dynamodb",
    config=Config(
        connect_timeout=2,
        read_timeout=3,
        retries={"total_max_attempts": 2}
    )
)

s3 = boto3.client(
    "s3",
    region_name=region,
    endpoint_url=f"https://s3.{region}.amazonaws.com",
    config=Config(
        signature_version="s3v4",
        s3={"addressing_style": "virtual"}
    )
)


def store(data, measured_at):   #запис даних
    try:
        client.put_item(
            TableName=os.environ["RAW_TABLE"],
            Item={
                "sensor_id": {
                    "S": data["sensor_id"]
                },
                "measured_at": {
                    "S": format_time(measured_at)
                },
                "sensor_type": {
                    "S": data["sensor_type"]
                },
                "raw_json": {
                    "S": json.dumps(
                        data,
                        ensure_ascii=True,
                        allow_nan=False
                    )
                }
            },
            ConditionExpression="attribute_not_exists(sensor_id)" #запис якщо ел з цим ключем нема(ідемпотентність)
        )

    except ClientError as exc:
        if (
            exc.response["Error"]["Code"]
            != "ConditionalCheckFailedException"
        ):
            raise


def history(sensor_id, start, end, limit):
    rows = []

    args = {   #шукаємо записи конкретного датчика за певний проміжок часу
        "TableName": os.environ["RAW_TABLE"],
        "KeyConditionExpression": (
            "sensor_id = :id "
            "AND measured_at BETWEEN :start AND :end"
        ),
        "ExpressionAttributeValues": {
            ":id": {
                "S": sensor_id
            },
            ":start": {
                "S": format_time(start)
            },
            ":end": {
                "S": format_time(end)
            }
        },
        "ScanIndexForward": False,
        "ConsistentRead": True
    }

    while len(rows) < limit:
        result = client.query(
            **args,
            Limit=limit - len(rows)
        )

        rows.extend(
            json.loads(item["raw_json"]["S"])
            for item in result.get("Items", [])
        )

        if not result.get("LastEvaluatedKey"):
            break

        args["ExclusiveStartKey"] = result["LastEvaluatedKey"]

    return [with_image(row) for row in rows]


def with_image(row):
    if (
        row.get("sensor_type") == "camera"
        and row.get("object_key")
    ):
        row["image_url"] = s3.generate_presigned_url(
            "get_object",
            Params={
                "Bucket": os.environ["CAMERA_BUCKET"],
                "Key": row["object_key"]
            },
            ExpiresIn=300
        )

        row["image_url_expires_in"] = 300

    return row