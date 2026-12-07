import hmac
import json
import logging
import os
from datetime import datetime, timezone

from database import connect, ensure_schema, parse_time, format_time
from raw_store import history as raw_history, with_image

logger = logging.getLogger()
logger.setLevel(logging.INFO)


def response(status, body):
    return {'statusCode': status, 'headers': {'Content-Type': 'application/json; charset=utf-8'},
            'body': json.dumps(body, ensure_ascii=True, allow_nan=False)}


def lambda_handler(event, context):
    headers = {k.lower(): v for k, v in (event.get('headers') or {}).items()}
    key = headers.get('x-api-key') or ''
    if not hmac.compare_digest(key.encode('utf-8'), os.environ['API_KEY'].encode('utf-8')):
        return response(403, {'error': 'Invalid API key'})

    sensor_id = (event.get('pathParameters') or {}).get('sensor_id')
    params = event.get('queryStringParameters') or {}
    try:
        if not sensor_id or len(sensor_id) > 128:
            raise ValueError('Invalid sensor_id')
        start = parse_time(params.get('from', '1970-01-01T00:00:00Z'))
        end = parse_time(params.get('to', datetime.now(timezone.utc).isoformat()))
        limit = int(params.get('limit', '100'))
        source = params.get('source', 'sql')
        if source not in ('sql', 'nosql'):
            raise ValueError('source must be sql or nosql')
        if start > end:
            raise ValueError('from must not be later than to')
        if not 1 <= limit <= 1000:
            raise ValueError('limit must be between 1 and 1000')
    except (ValueError, TypeError, OverflowError) as exc:
        return response(400, {'error': str(exc)})

    conn = None
    try:
        if source == 'nosql':
            return response(200, raw_history(sensor_id, start, end, limit))
        conn = connect()
        ensure_schema(conn)
        with conn.cursor() as cursor:
            cursor.execute('''
                SELECT sensor_id, sensor_type, measurement_value, unit,
                       latitude, longitude, measured_at, is_anomaly, object_key
                FROM measurements
                WHERE sensor_id = %s AND measured_at BETWEEN %s AND %s
                ORDER BY measured_at DESC
                LIMIT %s
            ''', (sensor_id, start, end, limit))
            rows = cursor.fetchall()
        return response(200, [with_image({
            'sensor_id': row['sensor_id'],
            'sensor_type': row['sensor_type'],
            'value': row['measurement_value'],
            'unit': row['unit'],
            'location': {'lat': row['latitude'], 'lon': row['longitude']},
            'measured_at': format_time(row['measured_at']),
            'is_anomaly': bool(row['is_anomaly']),
            **({'object_key': row['object_key']} if row['object_key'] else {}),
        }) for row in rows])
    except Exception:
        logger.exception('History query failed')
        return response(500, {'error': 'Database query failed'})
    finally:
        if conn is not None:
            conn.close()
