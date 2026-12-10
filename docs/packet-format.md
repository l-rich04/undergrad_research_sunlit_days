# Packet format v1

What the sensor node transmits and how the base station decodes it. The
node sketch and the receiver script are both written against this file,
so if the two ever disagree about a byte, this document is what settles
it.

**Payload: 11 bytes. Byte order: big-endian (most significant byte
first). Version: 1.**

## Fields

| Offset | Field | Size | Signed | Scale | Offset | Units | Range |
|---|---|---|---|---|---|---|---|
| 0 | Format version | 1 | unsigned | 1 | 0 | — | always 1 |
| 1 | Packet counter | 2 | unsigned | 1 | 0 | — | 0 to 65535 |
| 3 | Temperature (BME280) | 2 | signed | 10 | 0 | °C | −40 to 60 |
| 5 | Humidity (BME280) | 1 | unsigned | 1 | 0 | % | 0 to 100 |
| 6 | Wind speed | 2 | unsigned | 10 | 0 | m/s | 0 to 60 |
| 8 | Rain tips | 2 | unsigned | 1 | 0 | tips | 0 to 65535 |
| 10 | Station pressure | 1 | unsigned | 1 | 850 | hPa | 850 to 1000 |

## Reading a value

```
value = (raw / scale) + offset
```

So a temperature of 24.3 °C travels as the signed 16-bit integer 243.
A station pressure of 934 hPa travels as the single byte 84.

## Rules

**Check the version byte first.** If byte 0 is not a version the
receiver knows, discard the packet rather than decoding it. Without this
check an outdated receiver will turn a newer packet into numbers that
look plausible and are wrong, which is harder to notice than a crash.

**Add new fields at the end.** Inserting a field in the middle shifts
every offset after it and silently breaks code written against the old
layout. Appending keeps existing offsets valid.

**Bump the version when the layout changes.** Any change to a field's
size, scale, offset, or position is a new version.

## Notes on specific fields

**Packet counter** is not a measurement. It increments on every
transmission so the base station can detect dropped packets. It wraps
from 65535 back to 0, which the receiver has to account for when
counting gaps.

**Rain is a tip count, not a depth.** One tip is 0.011 in of rain. The
base station multiplies. Sending inches would mean either rounding a
single tip away or spending bytes on a conversion the node has no reason
to perform.

**Station pressure is Johnstown station pressure, not sea level.** The
offset of 850 exists because pressure here runs roughly 909 to 954 hPa
and never approaches zero, so the low end of the range is dead weight.
Subtracting 850 fits the field in one byte. Sea level pressure, if
wanted, is derived at the base station.

**Temperature is Celsius** because the BME280 reports Celsius natively,
Celsius needs a narrower range than Fahrenheit for the same precision,
and comparison datasets (NOAA, NSRDB) are metric. Convert for display,
not for transmission.

**Dew point is not transmitted.** It is derived from temperature and
humidity, both already present. Sending it would spend bytes on a value
the base station can compute, and create a third number that can
contradict the other two.

## Design decisions

**Ranges come from datasheets, not from historical data.** One year of
observations tells you what was typical, not what is possible. Sizing
temperature to the coldest reading in 2025 (−23.9 °C) would overflow on
the first colder night and produce a plausible-looking wrong answer.

**Precision is bounded by sensor accuracy.** The BME280's humidity is
accurate to about ±3 %, so whole percent is honest and a decimal place
would be invented. Its pressure is accurate to about ±1 hPa, so scale 1
is right there too.

**Packets are small because transmitting is expensive, not because
storage is.** LoRa trades bandwidth for range, so airtime scales with
byte count, and the radio is the largest power draw on a node running
from a 2 W panel through a Johnstown winter. Once a packet reaches the
base station it is expanded into whatever readable form is convenient.

## Deferred to v2

Left out deliberately to get the pipeline working, not overlooked:

- **Irradiance** (pyranometer, 0 to 2000 W/m²). This is the project's
  headline measurement and should land first.
- **Probe temperature** (DS18B20, −55 to 125 °C), the cross-check
  against the BME280. Two sensors disagreeing is how a failure gets
  noticed.
- **Battery voltage** (3.0 to 4.2 V), read from an analog pin on the
  MKR WAN 1310 rather than from a separate sensor.
