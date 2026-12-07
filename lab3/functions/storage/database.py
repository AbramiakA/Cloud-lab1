import os
from datetime import datetime, timezone
from pathlib import Path

import pymysql
from pymysql.cursors import DictCursor


def connect():
    return pymysql.connect(
        host=os.environ['DB_HOST'],
        user=os.environ['DB_USER'],
        password=os.environ['DB_PASSWORD'],
        database=os.environ['DB_NAME'],
        port=3306,
        charset='utf8mb4',
        cursorclass=DictCursor,
        connect_timeout=5,
        read_timeout=5,
        write_timeout=5,
        autocommit=False,
        init_command="SET time_zone = '+00:00'",
        ssl_ca=str(Path(__file__).with_name('global-bundle.pem')),
        ssl_verify_cert=True,
        ssl_verify_identity=True,
    )


def ensure_schema(conn):
    schema = Path(__file__).with_name('schema.sql').read_text(encoding='utf-8')
    with conn.cursor() as cursor:
        cursor.execute(schema)
        cursor.execute("SHOW COLUMNS FROM measurements LIKE 'object_key'")
        if cursor.fetchone() is None:
            try:
                cursor.execute('ALTER TABLE measurements ADD COLUMN object_key VARCHAR(512) NULL')
            except pymysql.err.OperationalError as exc:
                if exc.args[0] != 1060:  # concurrent migration already added the column
                    raise
    conn.commit()


def parse_time(value):
    if not isinstance(value, str):
        raise ValueError('Timestamp must be a string')
    dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if dt.tzinfo is None:
        raise ValueError('Timestamp must include a time zone')
    dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    if dt.year < 1000:
        raise ValueError('Timestamp is outside MySQL DATETIME range')
    return dt


def format_time(dt):
    return dt.isoformat(timespec='microseconds') + 'Z'
