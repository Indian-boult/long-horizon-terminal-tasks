"""Unit tests for tests/reference.py, the contract implementation the verifier
trusts. Each test pins one contract rule on a tiny hand-written input."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests"))
import reference  # noqa: E402

STATIONS = (
    "station_id,station_name,city,timezone,utc_offset_hours\n"
    "LKP-01,Union Depot,Lakeport,America/Chicago,-6\n"
    "SGF-01,Café Alameda,Saguaro Flats,America/Phoenix,-7\n"
)
NL_HEADER = "ride_id,rider_id,start_station,started_at,ended_at,revision,status\n"
CR_HEADER = "trip_id,member_id,station_name,start_time,end_time,rev,state\n"


def make_set(tmp_path, batches):
    """batches: list of lists of (operator, encoding, text, bom)."""
    (tmp_path / "reference").mkdir()
    (tmp_path / "reference" / "stations.csv").write_text(STATIONS, encoding="utf-8")
    for i, files in enumerate(batches, start=1):
        b = tmp_path / "incoming" / f"batch-{i:04d}"
        b.mkdir(parents=True)
        entries = []
        for op, enc, text, bom in files:
            data = text.encode(enc)
            if bom:
                data = b"\xef\xbb\xbf" + data
            (b / f"{op}_rides.csv").write_bytes(data)
            entries.append({"file": f"{op}_rides.csv", "operator": op, "encoding": enc})
        (b / "MANIFEST.json").write_text(json.dumps({"batch": b.name, "files": entries}))
    return reference.build(tmp_path / "incoming", tmp_path / "reference" / "stations.csv")


def nl(rid, rev="1", status="completed", start="2026-11-02T15:00:00Z",
       end="2026-11-02T15:20:00Z", rider="U1", station="Union Depot"):
    return f"{rid},{rider},{station},{start},{end},{rev},{status}\n"


def test_parse_ts_keeps_offset():
    assert reference.parse_ts("2026-10-30T22:12:40-07:00").isoformat() == "2026-10-31T05:12:40+00:00"
    with pytest.raises(ValueError):
        reference.parse_ts("2026-10-30 22:12:40")


def test_windows_1252_and_bom(tmp_path):
    cr = CR_HEADER + "7,U9,Café Alameda,2026-11-02T08:00:00-07:00,2026-11-02T08:10:00-07:00,1,done\n"
    out = make_set(tmp_path, [[("cactusride", "windows-1252", cr, False),
                               ("northloop", "utf-8", NL_HEADER + nl("7"), True)]])
    assert [(r["operator"], r["start_station_id"]) for r in out["rides"]] == [
        ("cactusride", "SGF-01"), ("northloop", "LKP-01")]


def test_highest_revision_wins_in_any_order_and_void(tmp_path):
    b1 = NL_HEADER + nl("1") + nl("2") + nl("3", rev="2")
    b2 = NL_HEADER + nl("1", rev="2", rider="U5") + nl("2", rev="2", status="void") + nl("3", rev="1")
    out = make_set(tmp_path, [[("northloop", "utf-8", b1, False)],
                              [("northloop", "utf-8", b2, False)]])
    rides = {r["ride_id"]: r for r in out["rides"]}
    assert set(rides) == {"1", "3"}
    assert rides["1"]["rider_id"] == "U5" and rides["3"]["revision"] == 2


def test_rejected_correction_is_ignored(tmp_path):
    b1 = NL_HEADER + nl("1")
    b2 = NL_HEADER + nl("1", rev="2", station="Nowhere")
    out = make_set(tmp_path, [[("northloop", "utf-8", b1, False)],
                              [("northloop", "utf-8", b2, False)]])
    assert [r["revision"] for r in out["rides"]] == [1]
    assert out["rejects"] == {"unknown_station": 1}


def test_reject_order(tmp_path):
    rows = (nl("1", rider="") + nl("2", rev="x", station="Nowhere")
            + nl("3", station="Nowhere", end="2026-11-02T14:00:00Z")
            + nl("4", end="2026-11-02T14:00:00Z") + nl("5", start="2026-11-02 15:00:00"))
    out = make_set(tmp_path, [[("northloop", "utf-8", NL_HEADER + rows, False)]])
    assert out["rejects"] == {"missing_field": 1, "bad_value": 2, "unknown_station": 1,
                              "bad_interval": 1}


def test_identities_are_operator_scoped(tmp_path):
    cr = CR_HEADER + "1,U1,Café Alameda,2026-11-02T08:00:00-07:00,2026-11-02T08:10:00-07:00,1,done\n"
    rl = ("started_at,ride_id,rider_id,start_station,ended_at,revision,status\n"
          "2026-11-02T15:30:00+00:00,1,U1,Café Alameda,2026-11-02T15:40:00+00:00,1,completed\n")
    out = make_set(tmp_path, [[("cactusride", "windows-1252", cr, False),
                               ("riverline", "utf-8", rl, False)]])
    assert len(out["rides"]) == 2
    assert out["report"] == [["2026-11-02", "SGF-01", "Café Alameda", "Saguaro Flats",
                              "2", "1200", "2"]]


def test_local_date_uses_dst(tmp_path):
    # 05:30Z on Oct 31 is 00:30 CDT (Oct 31); a fixed -6 offset would say Oct 30.
    out = make_set(tmp_path, [[("northloop", "utf-8", NL_HEADER + nl(
        "1", start="2026-10-31T05:30:00Z", end="2026-10-31T05:50:00Z"), False)]])
    assert out["rides"][0]["local_date"] == "2026-10-31"


def test_ids_are_opaque_strings(tmp_path):
    # 0417 and 417 are different rides of the same operator, kept as delivered.
    rows = nl("0417", rider="007") + nl("417", rider="7", station="Union Depot")
    out = make_set(tmp_path, [[("northloop", "utf-8", NL_HEADER + rows, False)]])
    assert sorted((r["ride_id"], r["rider_id"]) for r in out["rides"]) == [("0417", "007"), ("417", "7")]
    assert out["report"][0][4:] == ["2", "2400", "2"]


def test_revisions_compare_as_numbers(tmp_path):
    b1 = NL_HEADER + nl("1", rev="9", rider="U9")
    b2 = NL_HEADER + nl("1", rev="12", rider="U12")
    out = make_set(tmp_path, [[("northloop", "utf-8", b1, False)],
                              [("northloop", "utf-8", b2, False)]])
    assert [(r["revision"], r["rider_id"]) for r in out["rides"]] == [(12, "U12")]


def test_cancelled_ride_comes_back(tmp_path):
    b1 = NL_HEADER + nl("1") + nl("1", rev="2", status="void")
    b2 = NL_HEADER + nl("1", rev="3") + nl("1", rev="2", status="void")  # late re-send of the void
    out = make_set(tmp_path, [[("northloop", "utf-8", b1, False)],
                              [("northloop", "utf-8", b2, False)]])
    assert [r["revision"] for r in out["rides"]] == [3]


def test_rejected_cancellation_cancels_nothing(tmp_path):
    # A void row with end = start fails bad_interval like any other row.
    b1 = NL_HEADER + nl("1")
    b2 = NL_HEADER + nl("1", rev="2", status="void", end="2026-11-02T15:00:00Z")
    out = make_set(tmp_path, [[("northloop", "utf-8", b1, False)],
                              [("northloop", "utf-8", b2, False)]])
    assert [r["revision"] for r in out["rides"]] == [1]
    assert out["rejects"] == {"bad_interval": 1}


def test_duration_across_fall_back(tmp_path):
    # 01:40 CDT to 01:10 CST on 2026-11-01 is 30 minutes.
    rl = ("started_at,ride_id,rider_id,start_station,ended_at,revision,status\n"
          "2026-11-01T01:40:00-05:00,1,U1,Union Depot,2026-11-01T01:10:00-06:00,1,completed\n")
    out = make_set(tmp_path, [[("riverline", "utf-8", rl, True)]])
    ride = out["rides"][0]
    assert (ride["duration_seconds"], ride["local_date"]) == (1800, "2026-11-01")


def test_encoding_can_change_between_batches(tmp_path):
    row = "7,U9,Café Alameda,2026-11-02T08:00:00-07:00,2026-11-02T08:10:00-07:00,{rev},done\n"
    out = make_set(tmp_path, [[("cactusride", "windows-1252", CR_HEADER + row.format(rev=1), False)],
                              [("cactusride", "utf-8", CR_HEADER + row.format(rev=2), False)],
                              [("cactusride", "latin-1", CR_HEADER + row.format(rev=3), False)]])
    assert [(r["revision"], r["start_station_id"]) for r in out["rides"]] == [(3, "SGF-01")]
    assert out["rejects"] == {}
