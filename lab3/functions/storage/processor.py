import json
import logging
import math
import re
from datetime import timedelta, datetime

from database import connect, ensure_schema, parse_time
from raw_store import store

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# unit, normal lower bound, normal upper bound
RULES = {
    'temperature': ('°C', -40, 60),
    'humidity': ('%', 0, 100),
    'light': ('lx', 0, 100000),
    'camera': ('B', 1, 1048576),
}

INSERT_SQL = '''
    INSERT INTO measurements
        (sensor_id, measured_at, sensor_type, measurement_value, unit,
         latitude, longitude, is_anomaly, message_id, object_key)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
    ON DUPLICATE KEY UPDATE sensor_id = sensor_id
'''


def number(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError('Expected a finite number')
    return value


def process(data, message_id):
    sensor_id = data['sensor_id']
    sensor_type = data['sensor_type']
    if not isinstance(sensor_id, str) or not sensor_id.strip() or len(sensor_id) > 128:
        raise ValueError('Invalid sensor_id')
    if sensor_type not in RULES:
        raise ValueError('Unsupported sensor type')
    unit, lower, upper = RULES[sensor_type]
    if data['unit'] != unit:
        raise ValueError('Incorrect unit for sensor type')
    value = number(data['value'])
    lat = number(data['location']['lat'])
    lon = number(data['location']['lon'])
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError('Invalid coordinates')
    timestamp = data['measured_at']
    if not isinstance(timestamp, str) or datetime.fromisoformat(timestamp.replace('Z', '+00:00')).utcoffset() != timedelta(0):
        raise ValueError('Measurement time must be in UTC')
    measured_at = parse_time(timestamp)
    object_key = None
    if sensor_type == 'camera':
        object_key = data.get('object_key')
        if not isinstance(object_key, str) or not re.fullmatch(
                r'camera/' + re.escape(sensor_id) + r'/[0-9a-f]{32}\.png', object_key):
            raise ValueError('Invalid camera object_key')
        if type(value) is not int or not 1 <= value <= 1048576:
            raise ValueError('Invalid camera image size')
    anomaly = not lower <= value <= upper
    return (sensor_id, measured_at, sensor_type, value, unit,
            lat, lon, anomaly, message_id, object_key)


def lambda_handler(event, context):
    # Diagnostic invocation through AWS IAM only, not an HTTP route.
    if event.get('action') == 'stats' and 'Records' not in event:
        conn = connect()
        try:
            ensure_schema(conn)
            with conn.cursor() as cursor:
                cursor.execute('''SELECT sensor_type, COUNT(*) AS total,
                    SUM(is_anomaly) AS anomalies FROM measurements
                    GROUP BY sensor_type ORDER BY sensor_type''')
                rows = cursor.fetchall()
                return {'sensors': [dict(sensor_type=r['sensor_type'],
                    total=int(r['total']), anomalies=int(r['anomalies'])) for r in rows]}
        finally:
            conn.close()

    records = event['Records']
    failures = []
    conn = None
    try:
        conn = connect()
        ensure_schema(conn)
    except Exception:
        logger.exception('Database connection or schema initialization failed')
        if conn is not None:
            conn.close()
        return {'batchItemFailures': [
            {'itemIdentifier': record['messageId']} for record in records]}

    try:
        for record in records:
            message_id = record['messageId']
            try:
                data = json.loads(record['body'])
                values = process(data, message_id)
                store(data, values[1])
                with conn.cursor() as cursor:
                    cursor.execute(INSERT_SQL, values)
                    inserted = cursor.rowcount == 1
                conn.commit()
                logger.info('%s sensor=%s message=%s anomaly=%s',
                            'Stored' if inserted else 'Duplicate skipped',
                            values[0], message_id, values[7])
            except Exception:
                logger.exception('Processing failed for message=%s', message_id)
                failures.append({'itemIdentifier': message_id})
                try:
                    conn.rollback()
                except Exception:
                    # A lost connection invalidates the remaining records too.
                    logger.exception('Rollback failed; retrying entire batch')
                    return {'batchItemFailures': [
                        {'itemIdentifier': item['messageId']} for item in records]}
        return {'batchItemFailures': failures}
    finally:
        conn.close()
