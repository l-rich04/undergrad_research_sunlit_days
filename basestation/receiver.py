"""
Base station receiver - packet decoding.

Turns a line of hex from the sensor node into readable values, following
docs/packet-format.md. Nothing here touches the serial port or the
database yet; this is just the decoder, so it can be tested without any
hardware attached.

Run it directly to check the decoder against known packets:
    python receiver.py
"""

import struct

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

    print(f"\n{passed} passed, {failed} failed")
    return failed == 0


if __name__ == "__main__":
    _run_tests()