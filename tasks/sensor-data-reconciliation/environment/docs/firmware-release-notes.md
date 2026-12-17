# Sensor firmware release notes

Release history of the sensor firmware, newest first, followed by the field
upgrade procedure. Only releases that are or were in service on this network
are listed.

## Version numbers

Versions have the form `MAJOR.MINOR.PATCH`. Versions are ordered by comparing
the three parts as integers, left to right: `1.9.7` is older than `1.10.0`,
and `1.10.0` is older than `1.10.3`. Comparing version strings as text gets
this wrong.

## Measurement units by version

| firmware | temperature | relative humidity |
|---|---|---|
| older than 1.10.0 | degrees Fahrenheit, resolution 0.1 | fraction from 0 to 1, resolution 0.0001 |
| 1.10.0 and newer | degrees Celsius, resolution 0.01 | percent from 0 to 100, resolution 0.1 |

One release does not follow this table; see the known issues of 1.10.0 below.

Conversion to canonical units:

- degrees Celsius = (degrees Fahrenheit - 32) x 5 / 9
- percent = fraction x 100

Rows in the exports do not record the firmware version. The version a sensor
ran when it took a reading comes from the firmware inventory and the FIRMWARE
lines of the maintenance log (section 4.3 of `operations-handbook.md`).

## Release history

### 1.10.3

- Radio: shorter retry back-off on congested gateways.
- Battery gauge: fixed a reading that stuck at 100 percent after a swap.
- No change to units or resolution.

### 1.10.2

- Fixed a rare reboot when the gateway answered during a sample.
- No change to units or resolution.

### 1.10.1

- Humidity is reported in percent as the 1.10.0 notes intended (see the known
  issue of 1.10.0).
- Lower power use while waiting for the gateway.

### 1.10.0

Breaking change to measurement units:

- Temperature is reported in degrees Celsius, resolution 0.01.
- Relative humidity is reported in percent, resolution 0.1.

Known issue, found after release: on 1.10.0 the humidity channel kept the old
encoding. Sensors running 1.10.0 write temperature in degrees Celsius but
humidity as a fraction from 0 to 1, resolution 0.0001, exactly as 1.9.x did.
Fixed in 1.10.1. Data written by 1.10.0 is not rewritten anywhere; convert
its humidity with `percent = fraction x 100`.

The radio stack of 1.10.x resets more often on some long-range links. Sites
with weak links were advised to stay on 1.9.7 until 1.10.3.

### 1.9.7

- Long-range radio profile for exposed sites.
- Temperature in degrees Fahrenheit, humidity as a fraction (unchanged).

### 1.9.4

- Watchdog for stuck humidity readings.
- Temperature in degrees Fahrenheit, humidity as a fraction (unchanged).

### 1.8.2

- Baseline release for the current hardware revision.
- Temperature in degrees Fahrenheit, humidity as a fraction.

## Field upgrade procedure

1. Check the battery; swap it first if it is under 30 percent.
2. Pair the field tablet with the sensor and push the image. The sensor
   reboots in under a minute and keeps its clock, settings and device id.
3. Confirm the version on the tablet. The upgrade app writes the FIRMWARE
   line to the maintenance log with the tablet's wall-clock time, which is the
   site's local time.
4. If the new release misbehaves (radio resets, stuck values), install the
   previous release again. This is logged as a FIRMWARE line like any other,
   with the older version after the arrow, and the sensor uses that older
   version's units from then on.
