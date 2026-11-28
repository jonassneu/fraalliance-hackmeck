import gzip
import json
import math

import numpy as np
import pandas as pd

from fra import nowstate as NS

T0 = pd.Timestamp("2026-11-20 12:00", tz="UTC")
H = math.radians(NS.RUNWAY_HEADING)


def plane(i, direction, along_km=-8.0, cross_m=-800.0, z=400.0, track=None, ground=False):
    """An aircraft in the runway frame: along-track km (negative = west of the field), cross-track m, height m."""
    a = along_km * 1000.0
    x = a * math.sin(H) + cross_m * math.cos(H)
    y = a * math.cos(H) - cross_m * math.sin(H)
    hdg = NS.RUNWAY_HEADING + (180.0 if direction == 25 else 0.0)
    return dict(id=f"ac{i}", x=x, y=y, z=z, on_ground=ground, track=hdg if track is None else track)


def write(root, ts, flights):
    d = root / f"{ts:%Y/%m/%d}"
    d.mkdir(parents=True, exist_ok=True)
    with gzip.open(d / f"{ts:%H%M%S}.json.gz", "wt") as f:
        json.dump({"time": int(ts.timestamp()), "flights": flights}, f)


def fill(root, start, minutes, flights_at):
    for m in minutes:
        ts = start + pd.Timedelta(minutes=m)
        write(root, ts, flights_at(m))


def test_runway_direction_keeps_finals_and_drops_the_rest():
    assert NS.runway_direction(plane(1, 25)) == 25
    assert NS.runway_direction(plane(2, 7, along_km=10)) == 7
    assert NS.runway_direction(plane(3, 25, cross_m=-2200)) == 25            # northern parallel runway
    assert NS.runway_direction(plane(4, 7, cross_m=9000)) is None            # downwind leg / other airfield
    assert NS.runway_direction(plane(5, 25, z=2400)) is None                 # too high
    assert NS.runway_direction(plane(6, 25, along_km=-40)) is None           # too far out
    assert NS.runway_direction(plane(7, 25, track=180.0)) is None            # Runway 18 West departure
    assert NS.runway_direction(plane(8, 25, ground=True)) is None
    assert NS.runway_direction(dict(id="x", x=0, y=0, z=300, on_ground=False, track=None)) is None


def test_count_takes_each_aircraft_once():
    snaps = [(T0 + pd.Timedelta(minutes=m), [("a", 25), ("b", 25), ("c", 7)]) for m in (0, 5, 10)]
    snaps.append((T0 + pd.Timedelta(minutes=15), [("c", 25), ("c", 25)]))    # c seen 3 x east, 2 x west -> east
    c = NS.count(snaps, T0, T0 + pd.Timedelta(minutes=28))
    assert c == dict(snapshots=4, west=2, east=1)
    assert NS.decide(c) == 25 and NS.decide(c, NS.CLEAR_SHARE) == 25
    assert NS.decide(dict(snapshots=6, west=2, east=0)) is None              # fewer than three aircraft
    assert NS.decide(dict(snapshots=6, west=3, east=3)) is None              # tie
    assert NS.decide(dict(snapshots=6, west=3, east=2), NS.CLEAR_SHARE) is None and NS.decide(dict(snapshots=6, west=3, east=2)) == 25


def test_state_from_current_traffic(tmp_path):
    fill(tmp_path, T0, range(0, 30, 5), lambda m: [plane(f"{m}-{k}", 7, along_km=-6 - k) for k in range(3)])
    s = NS.state(T0, root=tmp_path)
    assert (s["od"], s["fresh"], s["source"]) == (7, True, "recent")
    assert s["od_hour"] == T0.isoformat()


def test_switch_inside_the_hour_follows_the_newest_positions(tmp_path):
    # westbound until :10, eastbound from :15 on: most aircraft of the half hour flew west, the newest fly east
    def at(m):
        d, n = (25, 6) if m <= 10 else (7, 3)
        return [plane(f"{m}-{k}", d, along_km=-5 - k) for k in range(n)]
    fill(tmp_path, T0, range(0, 30, 5), at)
    s = NS.state(T0, root=tmp_path)
    assert s["windows"]["hour"]["west"] > s["windows"]["hour"]["east"]
    assert (s["od"], s["source"]) == (7, "recent")


def test_positions_after_the_cutoff_are_ignored(tmp_path):
    fill(tmp_path, T0, range(0, 30, 5), lambda m: [plane(f"{m}-{k}", 25, along_km=-6 - k) for k in range(3)])
    fill(tmp_path, T0, (30, 35, 40), lambda m: [plane(f"{m}-{k}", 7, along_km=-6 - k) for k in range(8)])
    assert NS.state(T0, root=tmp_path)["od"] == 25                           # a late run sees the same as the :30 run


def test_quiet_hour_carries_the_radar_direction(tmp_path):
    for k in range(0, 4):                                                    # watched, but nobody flew
        fill(tmp_path, T0 - k * NS.HOUR, range(0, 60 if k else 30, 5), lambda m: [])
    radar = dict(od_now=25, od_hour=T0 - 3 * NS.HOUR)
    s = NS.state(T0, radar=radar, root=tmp_path)
    assert (s["od"], s["fresh"], s["source"]) == (25, True, "carried-radar")


def test_newer_archive_hour_beats_the_radar(tmp_path):
    fill(tmp_path, T0, range(0, 30, 5), lambda m: [])
    fill(tmp_path, T0 - NS.HOUR, range(0, 60, 5), lambda m: [plane(f"{m}-{k}", 7, along_km=-6 - k) for k in range(2)])
    radar = dict(od_now=25, od_hour=T0 - 2 * NS.HOUR)                         # the radar still shows the old direction
    s = NS.state(T0, radar=radar, root=tmp_path)
    assert (s["od"], s["fresh"], s["source"]) == (7, True, "carried-archive")
    assert s["od_hour"] == (T0 - NS.HOUR).isoformat()


def test_archive_gap_is_not_fresh(tmp_path):
    fill(tmp_path, T0, (0, 5), lambda m: [plane(f"{m}-{k}", 25) for k in range(4)])
    s = NS.state(T0, root=tmp_path)                                          # two snapshots only
    assert s["fresh"] is False and s["od"] is None and "snapshots" in s["reason"]
    later = T0 + 5 * NS.HOUR                                                 # watched now, nobody flies, but the
    fill(tmp_path, later, range(0, 30, 5), lambda m: [])                     # hours since the radar hour are missing
    s = NS.state(later, radar=dict(od_now=25, od_hour=later - 3 * NS.HOUR), root=tmp_path)
    assert s["fresh"] is False and s["od"] is None and "gap" in s["reason"]


def test_unreadable_file_is_skipped(tmp_path):
    fill(tmp_path, T0, range(0, 30, 5), lambda m: [plane(f"{m}-{k}", 25, along_km=-6 - k) for k in range(3)])
    (tmp_path / f"{T0:%Y/%m/%d}" / "120700.json.gz").write_bytes(b"not gzip")
    s = NS.state(T0, root=tmp_path)
    assert s["od"] == 25 and s["windows"]["hour"]["snapshots"] == 6


def test_rollout_from_the_issue_hour_matches_the_lag_convention():
    """fra.decision.assemble_paths: a rollout that starts one hour after the last observed wind hour (state of the
    issue hour) puts the first simulated hour at the first step; the lag-2 layout is unchanged."""
    from fra import decision as D
    idx = pd.date_range(T0 - 30 * NS.HOUR, T0, freq="h")
    obs = pd.DataFrame({"u": np.arange(len(idx), dtype=float), "v": 0.0, "gust": 1.0}, index=idx)
    fut = np.full((2, 48, 3), -1.0)
    valid = pd.date_range(T0 + NS.HOUR, periods=48, freq="h")
    W0 = D.assemble_paths(obs, T0 + NS.HOUR, fut, 48, D.CHANNELS, valid=valid, obs_until=T0)
    assert W0.shape == (2, D.PAST + 48 + D.FUT, 3)
    assert (W0[:, D.PAST - 1, 0] == obs["u"].iloc[-1]).all() and (W0[:, D.PAST:, 0] == -1.0).all()
    W2 = D.assemble_paths(obs, T0 - NS.HOUR, fut, 50, D.CHANNELS, valid=valid, obs_until=T0)
    assert (W2[:, D.PAST + 1, 0] == obs["u"].iloc[-1]).all() and (W2[:, D.PAST + 2:, 0] == -1.0).all()
