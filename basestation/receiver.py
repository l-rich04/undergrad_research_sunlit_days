"""
Base station receiver - packet decoding.

Turns a line of hex from the sensor node into readable values, following
docs/packet-format.md, and stores them in SQLite. Nothing here touches
the serial port yet, so it all runs without hardware attached.

Run it directly to check the decoder and the database against known
packets:
    python receiver.py
"""

import sqlite3
import struct
from datetime import datetime, timezone
from pathlib import Path

# The packet layout as a struct format string. Each letter is one field,
# in packet order, and the whole thing describes all 11 bytes at once.
#
#   >  big-endian, most significant byte first (docs/packet-format.md)
#   B  version       1 byte,  unsigned
#   H  counter       2 bytes, unsigned
#   h  temperature   2 bytes, SIGNED (the only negative-capable field)
#   B  humidity      1 byte,  unsigned
#   H  wind speed    2 bytes, unsigned
#   H  rain tips     2 bytes, unsigned
#   B  pressure      1 byte,  unsigned
#
# Careful: struct only checks that the sizes add up to the buffer length.
# A format string with the right total but the wrong order parses happily
# and returns garbage, so the tests at the bottom matter.
PACKET_FORMAT = ">BHhBHHB"
PACKET_BYTES = struct.calcsize(PACKET_FORMAT)   # 11
EXPECTED_VERSION = 1

# Scale and offset per the spec. Kept as named constants so the numbers
# appear once rather than being sprinkled through the code.
TEMP_SCALE = 10
WIND_SCALE = 10
PRESSURE_OFFSET = 850
INCHES_PER_TIP = 0.011

# Database lives next to this file, so it does not matter which directory
# the script is run from.
HERE = Path(__file__).parent
DB_PATH = HERE / "readings.db"
SCHEMA_PATH = HERE / "schema.sql"


class PacketError(Exception):
    """Raised when a line is not a packet this decoder can read."""


def decode(hex_line):
    """
    Decode one line of hex into a dict of readings.

    Raises PacketError if the line is not a valid v1 packet. Refusing to
    decode is the point: a bad packet turned into plausible-looking
    numbers is worse than no packet at all, because nothing looks wrong.
    """
    hex_line = hex_line.strip()

    # 1. Hex string to raw bytes. Catches odd lengths and stray characters.
    try:
        raw = bytes.fromhex(hex_line)
    except ValueError as exc:
        raise PacketError(f"not valid hex: {hex_line!r}") from exc

    # 2. Length check. struct would raise anyway, but this message is clearer.
    if len(raw) != PACKET_BYTES:
        raise PacketError(f"expected {PACKET_BYTES} bytes, got {len(raw)}")

    # 3. Unpack all seven fields in one go.
    version, counter, temp_raw, humidity, wind_raw, tips, press_raw = \
        struct.unpack(PACKET_FORMAT, raw)

    # 4. Version check, before trusting anything else. An unknown version
    #    means the layout may have changed, so the offsets above no longer
    #    apply and every value after byte 0 is suspect.
    if version != EXPECTED_VERSION:
        raise PacketError(f"unknown packet version {version}")

    # 5. Apply scale and offset to get real units.
    return {
        "version": version,
        "counter": counter,
        "temp_c": temp_raw / TEMP_SCALE,
        "humidity": humidity,
        "wind_ms": wind_raw / WIND_SCALE,
        "rain_tips": tips,
        "pressure_hpa": press_raw + PRESSURE_OFFSET,
        "raw_hex": hex_line.upper(),
    }


def rain_inches(tips):
    """Bucket tips to inches. Stored as tips; converted only for display."""
    return tips * INCHES_PER_TIP


def utc_now():
    """Current time as an ISO 8601 UTC string, e.g. 2026-12-10T22:15:03Z.

    UTC, not local time, because local time repeats an hour when the
    clocks go back. The 2025 reference data has exactly that problem on
    2 November, where 01:54 appears twice.

    Stored as text, which SQLite has no date type for anyway. This format
    sorts chronologically as a plain string, so "last 24 hours" queries
    and ORDER BY both work without converting anything.
    """
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def open_db(db_path=DB_PATH, schema_path=SCHEMA_PATH):
    """Open the database, creating the file and table if needed.

    Safe to call every time the receiver starts: the schema uses
    CREATE TABLE IF NOT EXISTS, so an existing database is left alone.
    """
    conn = sqlite3.connect(db_path)

    # Return rows that can be read by column name rather than position,
    # so code says row["temp_c"] instead of row[5] and does not break
    # when a column is added.
    conn.row_factory = sqlite3.Row

    with open(schema_path) as f:
        conn.executescript(f.read())
    conn.commit()
    return conn


# Column order used for inserts. Defined once so the names and the
# placeholders below cannot drift apart.
COLUMNS = ["received_at", "version", "counter", "temp_c", "humidity",
           "wind_ms", "rain_tips", "pressure_hpa", "rssi"]

INSERT_SQL = (
    f"INSERT INTO readings ({', '.join(COLUMNS)}) "
    f"VALUES ({', '.join('?' * len(COLUMNS))})"
)


def save(conn, reading, received_at=None, rssi=None):
    """Store one decoded reading. Returns its row id.

    rssi is None over USB: the receiver has no radio, so signal strength
    is genuinely unknown. NULL says that; 0 would claim 0 dBm.
    """
    values = (
        received_at or utc_now(),
        reading["version"],
        reading["counter"],
        reading["temp_c"],
        reading["humidity"],
        reading["wind_ms"],
        reading["rain_tips"],
        reading["pressure_hpa"],
        rssi,
    )

    # The question marks are placeholders. Never build SQL by pasting
    # values into the string: placeholders let SQLite handle quoting and
    # types, and they are what stops SQL injection.
    cur = conn.execute(INSERT_SQL, values)

    # Without commit the insert sits in an open transaction and is thrown
    # away when the program exits. This is the step people forget.
    conn.commit()
    return cur.lastrowid


def recent(conn, limit=10):
    """The most recent readings, newest first."""
    return conn.execute(
        "SELECT * FROM readings ORDER BY received_at DESC, id DESC LIMIT ?",
        (limit,),
    ).fetchall()


def find_gaps(conn):
    """Packet numbers that appear to be missing.

    The counter is not a reliable unique id: it wraps at 65535 and
    restarts at 0 when the node reboots. So a decrease is treated as a
    restart rather than a huge gap, and only a forward jump counts as
    dropped packets.
    """
    rows = conn.execute("SELECT id, counter FROM readings ORDER BY id").fetchall()
    gaps = []
    for prev, curr in zip(rows, rows[1:]):
        step = curr["counter"] - prev["counter"]
        if step > 1:
            gaps.append((prev["counter"], curr["counter"], step - 1))
    return gaps


# ---------------------------------------------------------------------
# Self-tests. Run this file directly and every line should say PASS.
# ---------------------------------------------------------------------

def _run_tests():
    passed = failed = 0

    def check(label, got, want):
        nonlocal passed, failed
        if got == want:
            print(f"  PASS  {label}")
            passed += 1
        else:
            print(f"  FAIL  {label}: got {got!r}, wanted {want!r}")
            failed += 1

    # The packet decoded by hand from Serial Monitor on 2026-12-10.
    print("known good packet 010020004D46001C000254")
    r = decode("010020004D46001C000254")
    check("version",      r["version"],      1)
    check("counter",      r["counter"],      32)
    check("temperature",  r["temp_c"],       7.7)
    check("humidity",     r["humidity"],     70)
    check("wind speed",   r["wind_ms"],      2.8)
    check("rain tips",    r["rain_tips"],    2)
    check("pressure",     r["pressure_hpa"], 934)

    # Negative temperature. The whole reason that field is signed, and the
    # case that would silently break if it were unsigned: -15.5 C is sent
    # as -155, which is FF65 in two's complement. Read as unsigned that is
    # 65381, so the temperature would come out as 6538.1 C.
    print("\nnegative temperature (-15.5 C)")
    neg = struct.pack(PACKET_FORMAT, 1, 100, -155, 80, 0, 0, 80).hex()
    check("temperature",  decode(neg)["temp_c"], -15.5)

    # Field boundaries. Values chosen so that a misaligned format string
    # cannot accidentally produce the right answer.
    print("\nfield boundaries")
    edge = struct.pack(PACKET_FORMAT, 1, 65535, 600, 100, 600, 65535, 150).hex()
    d = decode(edge)
    check("max counter",  d["counter"],      65535)
    check("max temp",     d["temp_c"],       60.0)
    check("max humidity", d["humidity"],     100)
    check("max wind",     d["wind_ms"],      60.0)
    check("max tips",     d["rain_tips"],    65535)
    check("max pressure", d["pressure_hpa"], 1000)

    # Bad input must be refused, not decoded.
    print("\nrejecting bad input")
    for label, bad in [
        ("too short",      "0100200054"),
        ("too long",       "010020004D46001C00025400"),
        ("not hex",        "zzzz20004D46001C000254"),
        ("wrong version",  "020020004D46001C000254"),
        ("reset garbage",  "Q" * 22),
    ]:
        try:
            decode(bad)
            check(label, "accepted", "rejected")
        except PacketError:
            check(label, "rejected", "rejected")

    # Rain conversion
    print("\nrain conversion")
    check("2 tips in inches", round(rain_inches(2), 3), 0.022)

    # Database. Uses an in-memory database so running the tests never
    # touches the real readings.db on disk.
    print("\ndatabase")
    conn = open_db(":memory:")

    reading = decode("010020004D46001C000254")
    row_id = save(conn, reading, received_at="2026-12-10T22:15:03Z")
    check("insert returns id", row_id, 1)

    row = recent(conn, 1)[0]
    check("stored temperature", row["temp_c"], 7.7)
    check("stored pressure", row["pressure_hpa"], 934)
    check("stored timestamp", row["received_at"], "2026-12-10T22:15:03Z")
    check("rssi is NULL", row["rssi"], None)

    # Same counter twice must be allowed: the node restarting resets it.
    save(conn, reading, received_at="2026-12-10T22:15:13Z")
    check("duplicate counter allowed", len(recent(conn, 99)), 2)

    # Humidity above 100 is physically impossible, so the table refuses it.
    bad = dict(reading, humidity=150)
    try:
        save(conn, bad)
        check("humidity 150 refused", "accepted", "refused")
    except sqlite3.IntegrityError:
        check("humidity 150 refused", "refused", "refused")

    # Gap detection: 40, 41, 45 means three packets went missing.
    gap_conn = open_db(":memory:")
    for n in (40, 41, 45):
        gap_conn.execute(
            INSERT_SQL,
            (utc_now(), 1, n, 7.7, 70, 2.8, 0, 934, None),
        )
    gap_conn.commit()
    check("gap found", find_gaps(gap_conn), [(41, 45, 3)])

    # A counter going backwards is a node restart, not 65000 lost packets.
    restart_conn = open_db(":memory:")
    for n in (300, 301, 0, 1):
        restart_conn.execute(
            INSERT_SQL,
            (utc_now(), 1, n, 7.7, 70, 2.8, 0, 934, None),
        )
    restart_conn.commit()
    check("restart is not a gap", find_gaps(restart_conn), [])

    print(f"\n{passed} passed, {failed} failed")
    return failed == 0


if __name__ == "__main__":
    _run_tests()