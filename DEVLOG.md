# Development log

Newest entries first. This records decisions and surprises, not every
command run. If a choice here looks odd later, the reasoning is the point.

Dates marked *(approx)* are reconstructed from file timestamps rather
than notes, so they may be off by a few days.

---
## 2026-12-31

**Base station storing data.** `basestation/receiver.py` reads the serial
port, decodes v1 packets and writes them to SQLite. 43 rows captured in a
first run, counters sequential with no gaps. 29 self-tests cover the
decoder, the schema constraints and gap detection; the database tests run
in memory so they never touch readings.db.

Design notes: timestamps are UTC ISO 8601 so they sort as text and cannot
repeat an hour. The packet counter is not a unique key (it wraps at 65535
and resets on reboot), so rows get their own auto-numbered id and the
counter is used only for gap detection. rssi is nullable because over USB
there is no radio, and NULL says "unknown" where 0 would claim 0 dBm.


## 2026-12-10

**Packet format v1 defined.** Seven fields, 11 bytes total.
See `docs/packet-format.md`.

- **Version byte goes first.** Without it, a receiver running old code
  will decode a new packet into plausible-looking garbage rather than
  failing. One byte buys the ability to reject what you cannot read.
- **New fields append at the end, never in the middle.** Inserting a
  field shifts every byte offset after it and silently breaks any code
  written against the old layout.
- **Rain is sent as a tip count, not inches.** The tipping bucket
  resolves 0.011 in per tip. An earlier draft sent inches at scale 10,
  which rounds a single tip to 0.0 and loses it entirely. Tips are
  already whole numbers, so no scaling and no rounding. The base
  station multiplies by 0.011.
- **Station pressure fits in one byte** using design min 850 hPa and
  offset 850, giving a transmitted range of 0 to 150. Scale 1 is honest
  because the BME280 is only accurate to about +/-1 hPa. Sending the raw
  value would have needed two bytes to carry digits that never change.
- **Wind speed is m/s throughout.** An earlier draft had mph in the
  units column, m/s in the precision column, and a maximum of 60 that
  only made sense as m/s. Adding a units column caught this immediately,
  which is the argument for having one.
- **Design ranges come from datasheets, not from the 2025 data.** One
  year tells you what was typical, not what is possible. Sizing
  temperature to 2025's coldest reading (-23.9 C) would overflow on the
  first colder night, and the result would still look plausible.
- **Deferred to v2:** irradiance, probe temperature (DS18B20), battery
  voltage. Deliberately left out to prove the pipeline first, not
  overlooked. Irradiance is the headline measurement and needs to land
  in v2.
- **Dew point is not in the packet** and will not be. It is derived from
  temperature and humidity, both of which are already sent. Transmitting
  it would waste bytes and create a third value that can disagree with
  the other two.

---

## 2026-11-11

**Repository created** at `github.com/l-rich04/undergrad_research_sunlit_days`.
Public. Structure: `docs/`, `node/`, `receiver/`, `basestation/`,
`data/reference/`.

- Code and specifications live here; spreadsheets, documents and slides
  live on the team shared drive. Git cannot diff a `.xlsx`, so Office
  formats are in `.gitignore`.
- Repo is kept outside OneDrive. OneDrive syncs the `.git` directory
  while Git is writing to it, which causes lock conflicts and duplicated
  files, and it fails intermittently rather than cleanly.

**Dashboard test page built** for a 7 inch 1280x800 IPS display the
professor supplied. Single HTML file, simulated data, no backend.

- The hero element is today's irradiance curve against a clear-sky
  estimate. The gap between the two is the research question made
  visible, and the clear-sky ratio quantifies it.
- Curve is computed from real solar geometry for Johnstown's latitude
  and longitude, including the longitude correction that puts solar noon
  near 12:16 local standard time.
- Includes a link-lost state. A dashboard that shows stale readings as
  if they were live is worse than one that shows nothing.
- `simulate()` gets replaced by a `fetch()` against the base station API
  once that exists. Layout is settled before the hardware arrives.

**Team work log created** on the shared drive: one row per date, one
column per person, plus a meetings sheet separating what was discussed
from what was decided.

---

## Base station architecture *(approx, between 2026-10-29 and 2026-12-10)*

**No Raspberry Pi.** The Arduino UNO Q is the base station instead. It
runs Debian with Docker support, has 16 GB storage and dual-band Wi-Fi,
and its USB-C port carries video.

Data path: sensor node (MKR WAN 1310, LoRa) -> second MKR WAN 1310 as
receiver, connected by USB -> UNO Q (Python ingest, SQLite, FastAPI) ->
web app.

- **This diverges from the project slides,** which specify a LoRaWAN
  gateway with a built-in network server feeding a Raspberry Pi over
  MQTT. Without the gateway there is no network server and no MQTT, so
  this is plain point-to-point LoRa. **Needs confirming with the
  professor.**
- **SQLite rather than InfluxDB and Grafana,** which the slides name. The
  UNO Q has 2 GB of RAM and the data rate is a packet every few minutes.
- **No RTC in the packet.** The UNO Q timestamps on arrival, so its
  clock must stay network-synced. The packet counter is what detects
  dropped packets.
- **Store and forward:** the UNO Q keeps logging locally through an
  internet outage and uploads the backlog on reconnect.
- **Remote access is the only part needing the cloud.** Live tracking
  itself does not: the LoRa link and the local database work without
  internet. Campus networks commonly block inbound connections and
  isolate devices, so the UNO Q pushing readings outward to a small
  hosted backend is more likely to work than exposing it. The lobby
  screen then opens the same URL and need not be near the base station.
- **The 7 inch display is a development screen, not the lobby screen.**
  Useful as a layout constraint: a design that works small scales up,
  the reverse rarely does.

---

## 2026-10-29

**Reference weather data committed.** `data/reference/JST.csv`, a year of
observations from Johnstown-Cambria County Airport, from the Iowa
Environmental Mesonet ASOS archive. 13,778 rows across 364 days.

Replaced hand-copying monthly pages from Weather Underground, which was
slow, against their terms, and pulling from this same airport station
anyway. Two problems found in the data:

- **The precipitation column double-counts.** `p01i` is a running
  one-hour accumulation repeated on every observation within that hour.
  Summing all rows gives 105.59 in for 2025, against a Johnstown normal
  near 44 in. Counting one reading per clock hour gives 39.15 in. The
  formula was correct; the misunderstanding was about what the column
  meant, so only comparing the result against known local rainfall
  exposed it.
- **Three wind readings look like a sensor fault.** 2025-04-14 at 17:54,
  18:54 and 19:54 show 69, 69 and 80.5 mph sustained with a direction of
  exactly 0. Values left in place unaltered; excluding real-looking data
  is the professor's call.

Smaller findings, all in `data/reference/README.md`:

- `mslp` is sea level pressure. A BME280 reads station pressure. At
  696 m, station pressure is about 0.920x sea level, so Johnstown's real
  window is roughly 909 to 954 hPa, not 987 to 1037. This directly set
  the pressure field's design range.
- Pressure appears only on routine hourly observations, so 8,668 of
  13,778 rows carry it. Normal for ASOS.
- 2025-11-02 01:54 appears twice with two different real readings. The
  clocks went back, so that hour happened twice. An argument for logging
  our own station in UTC.
- 2025-12-31 is absent; the file covers 364 days.
- 3,062 precipitation entries are trace (under 0.01 in), stored as 0
  with a flag so totals are not inflated.

**No values were invented.** Missing readings are blank, with no
estimating, averaging or carrying forward. Three substitutions were made
and documented: trace rain to 0, elevation of 696 m from the airport's
surveyed field elevation, and one precipitation reading per hour.

Irradiance is not in this dataset. Airports do not measure it. NREL's
NSRDB is the source for satellite-derived GHI and has not been pulled
yet.

---

## 2026-10-26

**Parts list drafted** against the system architecture slides, covering
the rows the team spreadsheet had left blank.

Open questions raised for the professor, still unanswered:

- Gateway-and-Pi versus two MKRs and an UNO Q (see architecture above).
- **What is the Pixy2 meant to detect?** It tracks colored objects and is
  not built for sky or cloud imaging. A camera cannot send images over
  LoRa in any case, so it either stores locally or classifies on-device.
- **How will the irradiance cells be calibrated?** A borrowed reference
  pyranometer or comparison against a nearby NWS/NOAA station.

Not yet sourced: PV cells for irradiance with an ADS1115 and shunt
resistor, an MPPT charge controller, a ventilated radiation shield,
a uFL-to-SMA adapter, RJ11 breakout jacks, and a 915 MHz LoRa antenna if
one is not included with the MKR WAN 1310.

---

## 2026-10-25

Project brief received. Characterizing Sunlit Days: a multi-sensor study
of solar irradiance patterns and their environmental drivers in
Johnstown. Mentorship Fund project, University of Pittsburgh at
Johnstown, Fall 2026. Six students and a professor.

This log covers the data distribution and application side.
