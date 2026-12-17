-- Warehouse schema. Rebuilt from scratch on every run.

CREATE TABLE stations (
    station_id        TEXT    PRIMARY KEY,
    station_name      TEXT    NOT NULL UNIQUE,
    city              TEXT    NOT NULL,
    timezone          TEXT    NOT NULL,
    utc_offset_hours  INTEGER NOT NULL
);

-- Every row that passed validation, in arrival order.
CREATE TABLE staged_rows (
    seq               INTEGER PRIMARY KEY,
    batch             TEXT    NOT NULL,
    operator          TEXT    NOT NULL,
    ride_id           INTEGER NOT NULL,
    revision          TEXT    NOT NULL,
    status            TEXT    NOT NULL,
    rider_id          INTEGER NOT NULL,
    start_station_id  TEXT    NOT NULL REFERENCES stations (station_id),
    started_at_utc    TEXT    NOT NULL,
    ended_at_utc      TEXT    NOT NULL,
    duration_seconds  INTEGER NOT NULL,
    local_date        TEXT    NOT NULL
);

-- One row per ride that exists after corrections (contract section 7).
CREATE TABLE rides (
    operator          TEXT    NOT NULL,
    ride_id           INTEGER NOT NULL,
    revision          INTEGER NOT NULL,
    rider_id          INTEGER NOT NULL,
    start_station_id  TEXT    NOT NULL REFERENCES stations (station_id),
    started_at_utc    TEXT    NOT NULL,
    ended_at_utc      TEXT    NOT NULL,
    duration_seconds  INTEGER NOT NULL,
    local_date        TEXT    NOT NULL,
    PRIMARY KEY (operator, ride_id)
);

CREATE TABLE rejects (
    batch             TEXT    NOT NULL,
    source_file       TEXT    NOT NULL,
    line              INTEGER NOT NULL,
    operator          TEXT    NOT NULL,
    reason            TEXT    NOT NULL,
    detail            TEXT    NOT NULL
);
