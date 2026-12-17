# Field operations handbook, climate sensor network

Revision 7. Maintained by the field operations team. This handbook explains
how the network is run and how to read the records the field team keeps. The
file formats of the data exports are in `export-formats.md`; the firmware
history is in `firmware-release-notes.md`.

## 1. The network

The network measures air temperature and relative humidity every 15 minutes
at eight sites. Each site has one gateway, a small radio receiver that collects
readings from the sensors in range and forwards them to the data platform.

| file | content |
|---|---|
| `/app/data/sites.csv` | one row per site: `site_id`, `name`, `timezone` |
| `/app/data/registry/devices.csv` | which sensor was installed where, and when |
| `/app/data/registry/firmware_inventory.csv` | firmware on each sensor at the start of the records |
| `/app/data/maintenance.log` | everything the field team did to a sensor |
| `/app/data/exports/` | the readings themselves, see `export-formats.md` |

`timezone` in `sites.csv` is an IANA time zone name. Site staff, the field
tablets and the daily reports all work in the site's local time, including
daylight saving time changes, which do not happen on the same date
everywhere.

### 1.1 Sensors and device ids

Every physical sensor has a serial number printed on its case (`SN-1001`,
`SN-1002`, ...). The serial never changes. The data platform knows sensors by
a device id (`D-01`, `D-02`, ...) that is written into the sensor's settings
when it is registered at a site, and every exported reading carries that
device id, not the serial.

Hardware facts that matter for data work:

- A sensor samples on its own internal clock. The clock drifts by up to a few
  seconds a day; section 4.4 explains how drift is measured and corrected.
- A sensor keeps sampling and transmitting whenever it has power: on a
  workshop bench, in a van, in a storeroom. Those readings reach the platform
  through whatever gateway hears them, under whatever device id is still
  configured on the sensor.
- Batteries last about five months. A battery swap does not reset the clock
  or the settings.

### 1.2 Sites

Sites are numbered `S01` upwards. A site's gateway is installed once and does
not move. Coastal Lab runs on UTC all year because it shares equipment with an
observatory; every other site follows its civil time zone.

## 2. The registry

`registry/devices.csv` has the columns `device_id`, `serial`, `site_id`,
`valid_from`, `valid_to`. Both times are UTC with a `Z` suffix. `valid_from`
is inclusive, `valid_to` is exclusive, and an empty `valid_to` means the
registration is still open.

A row means: a reading reported under `device_id` whose instant `t` satisfies
`valid_from <= t < valid_to` was taken by sensor `serial`, installed at
`site_id`.

How the registry changes over a sensor's life:

- **Installation.** A new row opens with a device id that is free at the time.
- **Removal.** The row is closed. The device id is released and can later be
  given to a different sensor at a different site, so the same device id can
  appear on several rows. Always use the row whose interval contains the
  reading's instant.
- **Moving a sensor.** Removal at the old site, then a new row at the new
  site, often under a new device id. Weeks can pass in between while the
  sensor is checked in the workshop.
- **Decommissioning.** The row is closed and not reopened.

Readings that no registry row covers were taken off site (bench, transport,
storage) and are not measurements of any site. They are dropped from every
report, together with readings whose device id does not appear in the
registry at all.

The registry is the only authority on where a sensor was. `REREGISTER` and
`DECOMMISSION` lines in the maintenance log describe the same changes for
humans and are never needed for processing.

## 3. Daily site reports

The daily report gives, for each site, each local calendar day and each
metric, the number of valid readings and their mean, minimum and maximum.
Its rules, collected from the rest of this handbook:

- A reading counts at the site of the registry row that covers it, on the
  local calendar date at that site of the instant the reading was taken.
- The instant a reading was taken is its corrected time (section 4.4). A
  reading taken one minute before local midnight belongs to the day that is
  ending, whatever its raw time stamp says.
- Values are reported in canonical units (below): converted from the unit the
  sensor's firmware writes, then corrected by the calibration in force
  (sections 4.1 to 4.3).
- A metric that was not measured in a row (see `export-formats.md`, missing
  values) is left out of that metric's group only; the other metric of the
  same row still counts.
- Each reading counts once, however many export files contain it.

Canonical metrics:

| metric | unit |
|---|---|
| `temperature_c` | degrees Celsius |
| `humidity_pct` | relative humidity in percent, 0 to 100 |

## 4. The maintenance log

`maintenance.log` is written by the field tablets and merged nightly. One
event per line:

```
<time> <serial or -> <EVENT> <details ...>
```

Fields are separated by single spaces. Blank lines and lines starting with `#`
are comments. The second field is the serial of the sensor concerned, or `-`
for events about the whole network. The nightly merge sorts lines by the
instant of the event, so a line whose time is written in local time (see
FIRMWARE below) can look out of place next to its UTC neighbours.

`<time>` is UTC with a `Z` suffix for every event except FIRMWARE.

Event types:

| event | written by | used for processing |
|---|---|---|
| `CALIBRATION` | field tablet | yes, section 4.1 |
| `VOID` | data office | yes, section 4.2 |
| `FIRMWARE` | field tablet | yes, section 4.3 |
| `CLOCKSYNC` | gateway | yes, section 4.4 |
| `REREGISTER`, `DECOMMISSION` | data office | no, the registry is authoritative |
| `BATTERY` | field tablet | no |
| `NOTE` | anyone | no, free text |

`NOTE` lines are free text. Technicians use them to write down what they saw,
what they proposed and what they could not do. A value written in a NOTE line,
even one that looks like a calibration token, was never applied to anything.

### 4.1 CALIBRATION

A technician compares the sensor with a reference instrument and enters
offsets that correct its readings from then on.

```
2026-03-06T15:00:00Z SN-1003 CALIBRATION id=CAL-0002 temp_offset=+0.40C rh_offset=-2.0%
```

Details are an id token `id=CAL-nnnn`, unique in the log, followed by one or
more offset tokens:

| token | meaning |
|---|---|
| `temp_offset=<signed decimal>C` | temperature correction in degrees Celsius |
| `temp_offset=<signed decimal>F` | temperature correction in degrees Fahrenheit |
| `rh_offset=<signed decimal>%` | humidity correction in percentage points |

Some reference instruments read in Fahrenheit, so some technicians enter
temperature offsets in `F`. An offset is a temperature difference, not a
temperature: one degree Fahrenheit is 5/9 of a degree Celsius, so `-0.90F` is
`-0.50` degrees Celsius. Never subtract 32 from an offset.

How offsets apply:

1. An offset is added after the reading has been converted to canonical
   units: `corrected = canonical value + offset`.
2. A calibration applies to readings of that serial taken at or after the
   time of the CALIBRATION line.
3. A later calibration of the same serial and metric replaces the earlier
   offset for that metric. Offsets do not add up. An offset of zero removes
   the correction.
4. A metric that a CALIBRATION line does not mention keeps the offset it had.
5. Before its first calibration a sensor has offset 0 for both metrics.
6. Offsets belong to the physical sensor (the serial). They stay with the
   sensor when it is moved or registered under another device id.

### 4.2 VOID

When the data office finds that a calibration entry was wrong (wrong sensor,
reference instrument out of tolerance, a typing error), it does not edit the
log. It appends a VOID line:

```
2026-03-23T08:00:00Z SN-1012 VOID CAL-0006 reason: reference thermometer found out of tolerance
```

A voided calibration never took effect. Process the log as if the voided
CALIBRATION line did not exist, for every reading, including the readings
taken before the VOID line was written: the offset in force over that period
is whatever was in force without the voided entry. The time of a VOID line
only records when the error was found.

### 4.3 FIRMWARE

```
2026-03-24T09:20:00 SN-1003 FIRMWARE 1.9.4 -> 1.10.2
```

The upgrade app on the technician's tablet, unlike the rest of the tablet
software, records the upgrade with the wall-clock time at the site where the
sensor was installed on that day, without a time zone or an offset. Convert it
with that site's time zone (from `sites.csv`, through the registry) to get the
instant. The tablets never record an event inside a skipped or repeated local
hour, so the conversion is never ambiguous.

The details are the version before and the version after the change. The
version after the change applies to readings taken at or after the event.
Upgrades are not always upward: when a release misbehaves at a site, the team
installs an older version again, and the line says so. The firmware a sensor
runs at any moment is the version in `registry/firmware_inventory.csv`
(columns `serial`, `firmware`, `as_of`; the version at the `as_of` time),
changed by each FIRMWARE line for that serial in time order.

The firmware decides the units of everything the sensor writes; see
`firmware-release-notes.md`.

### 4.4 CLOCKSYNC

```
2026-03-20T08:52:00Z SN-1002 CLOCKSYNC skew=+18s
```

When a gateway notices that a sensor's clock has drifted, it measures the
skew and resets the sensor clock. The skew is the sensor clock minus true
time, in whole seconds, at the moment of the sync. A positive skew means the
sensor clock was ahead, so its time stamps were later than the true instants.

Drift builds up slowly and stays far below what the daily reports can
resolve, so the team treats a measured skew as constant over the whole period
it covers:

- A CLOCKSYNC covers the readings that sensor stamped after its previous
  CLOCKSYNC, up to this one. When there is no earlier CLOCKSYNC for the
  sensor, it covers all of the sensor's earlier readings.
- For a covered reading, `true instant = stamped time - skew`.
- Readings stamped after a sensor's last CLOCKSYNC are not corrected; their
  drift has not been measured yet. A sensor with no CLOCKSYNC line is never
  corrected.

Sensor clocks never drift by more than a few minutes, and no registry change,
calibration, firmware change or sync of a drifting sensor falls within a few
minutes of one of its readings, so the stamped time is good enough to find
out which sensor and which CLOCKSYNC a reading belongs to. Everything after
that (matching copies of a reading, the local date, the firmware and the
calibration in force) uses the true instant.

Which exports carry raw sensor time and which already carry the true instant
is described in `export-formats.md`.

### 4.5 BATTERY, REREGISTER, DECOMMISSION

Kept for the asset register. A battery swap does not affect the data.
REREGISTER and DECOMMISSION repeat what the registry already says.

## 5. Contacts and rota

Questions about the registry go to the data office mailbox; questions about
field work go to the site lead of the week. Neither mailbox is part of this
delivery: these documents and the data are the whole record.
