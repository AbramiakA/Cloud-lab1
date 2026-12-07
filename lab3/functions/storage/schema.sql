CREATE TABLE IF NOT EXISTS measurements (
    sensor_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
    measured_at DATETIME(6) NOT NULL,
    sensor_type VARCHAR(32) NOT NULL,
    measurement_value DOUBLE NOT NULL,
    unit VARCHAR(32) NOT NULL,
    latitude DOUBLE NOT NULL,
    longitude DOUBLE NOT NULL,
    is_anomaly BOOLEAN NOT NULL,
    message_id VARCHAR(64) NOT NULL,
    object_key VARCHAR(512) NULL,
    processed_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (sensor_id, measured_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
