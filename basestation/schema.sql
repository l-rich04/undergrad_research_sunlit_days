-- Base station database schema, packet format v1.
-- One row per packet received from the sensor node.
-- Column meanings follow docs/packet-format.md.

CREATE TABLE IF NOT EXISTS readings (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,

    -- When the base station received the packet, in UTC (ISO 8601).
    -- The packet carries no clock, so this is stamped on arrival.
    received_at   TEXT    NOT NULL,

    -- Packet format version, from byte 0. Tells old rows from new ones
    -- once the format changes.
    version       INTEGER NOT NULL,

    -- Packet counter, used to spot dropped packets. NOT unique: it wraps
    -- at 65535 and restarts at 0 whenever the node reboots.
    counter       INTEGER NOT NULL,

    temp_c        REAL    NOT NULL,                       -- degrees C
    humidity      INTEGER NOT NULL
                  CHECK (humidity BETWEEN 0 AND 100),     -- percent
    wind_ms       REAL    NOT NULL,                       -- metres per second
    rain_tips     INTEGER NOT NULL,                       -- bucket tips (x 0.011 in)
    pressure_hpa  INTEGER NOT NULL,                       -- station pressure

    -- Signal strength in dBm. NULL means unknown (e.g. data came over USB).
    rssi          INTEGER
);

-- Makes "readings from the last 24 hours" fast once there is a lot of data.
CREATE INDEX IF NOT EXISTS idx_readings_received_at
    ON readings (received_at);
