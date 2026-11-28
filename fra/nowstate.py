"""Flown operating direction of the CURRENT hour from archived live aircraft positions (no radar delay).

The radar tracks behind the labels are published about an hour late, so the official forecast issued at t knows the
flown direction of the hour [t-2h, t-1h) (fra.dataset.KNOWN_LAG_H = 2). ops/opensky_archive.py stores the aircraft
around the airport every 5 minutes (OpenSky Network, data/archive/opensky/). This module reads that archive, never
the API, and answers: which direction is flown in the hour [t, t+1h), as far as it can be seen when the hourly job
runs at t + 30 min?

    state(issue, radar=None) -> dict(od, fresh, source, od_hour, reason, windows, ...)

What counts as a movement here (`runway_direction`): an airborne aircraft at most 1,500 m above the field, at most
25 km from it along the runway axis, inside the strip of the three parallel runways (1.5 km margin) and flying within
20 degrees of the runway heading: final approach and initial climb. Traffic on the downwind legs, at the nearby
airfields (Egelsbach, Wiesbaden, Mainz) and on Runway 18 West is outside that box. Every aircraft counts once per
window, with the direction of most of its sightings.

Rule, in this order (CUTOFF_MIN = 28: only positions before t + 28 min are used, also in a late run, so every issue
hour sees the same information):
  1. "recent": the last RECENT_MIN minutes before the cut-off. Decisive with >= MIN_AIRCRAFT aircraft and a share of
     at least CLEAR_SHARE for one direction. After a switch inside the hour the rest of the hour is flown in the new
     direction, so the newest positions say what the label of the hour will be.
  2. "hour": all positions of [t, t + 28 min), majority of >= MIN_AIRCRAFT aircraft (a tie is not decisive).
  3. "carried": no decisive traffic in the current hour (night ban, quiet hour). The direction of the newest earlier
     hour is carried, looking back LOOKBACK_H hours like the labels (fra.labels.to_labels bridges the direction
     through the night ban): the majority of a complete earlier hour in the archive, or the radar state the official
     forecast uses (`radar`: fra.predict.flown_state(..., detail=True)), whichever hour is newer (the radar wins a
     tie: it is the label itself).
The state is `fresh` only if the archive really covers the time since the hour the direction comes from: at least
MIN_SNAPSHOTS_NOW positions files in [t, t + 28 min) and at least MIN_SNAPSHOTS_HOUR in every complete hour in
between. Otherwise nobody watched, a switch could have been missed, and the caller must fall back to the radar state
with the code path that was trained on it (`fresh` False, `reason` says why).

Validated against the radar labels in experiments/nowstate/validate_state.py.
"""

import gzip
import json
import math
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
ARCHIVE = ROOT / "data" / "archive" / "opensky"

RUNWAY_HEADING = 69.6            # 07 direction of the three parallel runways, degrees true (25 = + 180)
STRIP_M = (-2200.0, -300.0)      # cross-track position of the outer centre lines (07L/25R, 07R/25L) in the frame below
STRIP_MARGIN_M = 1500.0
ALONG_MAX_M = 25_000.0
HEIGHT_MAX_M = 1500.0            # above the field
TRACK_TOL_DEG = 20.0

CUTOFF_MIN = 28                  # positions before issue + 28 min (the job runs at :30)
RECENT_MIN = 15
MIN_AIRCRAFT = 3
CLEAR_SHARE = 2 / 3
LOOKBACK_H = 9                   # as fra.predict.flown_state
MIN_SNAPSHOTS_NOW = 3            # of 6 possible in [t, t + 28 min)
MIN_SNAPSHOTS_HOUR = 6           # of 12 possible in a complete hour

HOUR = pd.Timedelta(hours=1)


def _utc(t):
    t = pd.Timestamp(t)
    return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")


def _angdiff(a, b):
    return abs((a - b + 180.0) % 360.0 - 180.0)


def runway_direction(f):
    """25 / 7 for an aircraft on final approach or initial climb of the parallel runways, else None.
    f: one aircraft of an archived snapshot (x, y metres east / north of the aerodrome reference point, z metres
    above the field, track degrees, on_ground)."""
    try:
        if f.get("on_ground") or f.get("track") is None:
            return None
        x, y, z, track = float(f["x"]), float(f["y"]), float(f["z"]), float(f["track"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (0 < z <= HEIGHT_MAX_M):
        return None
    h = math.radians(RUNWAY_HEADING)
    along = x * math.sin(h) + y * math.cos(h)
    cross = x * math.cos(h) - y * math.sin(h)
    if abs(along) > ALONG_MAX_M or not (STRIP_M[0] - STRIP_MARGIN_M <= cross <= STRIP_M[1] + STRIP_MARGIN_M):
        return None
    if _angdiff(track, RUNWAY_HEADING + 180.0) <= TRACK_TOL_DEG:
        return 25
    if _angdiff(track, RUNWAY_HEADING) <= TRACK_TOL_DEG:
        return 7
    return None


def snapshot_files(t_from, t_to, root=None):
    """[(time, path)] of the archived snapshots with t_from <= time < t_to (time from the file name, UTC)."""
    root = Path(root) if root is not None else ARCHIVE
    t_from, t_to = _utc(t_from), _utc(t_to)
    out = []
    day = t_from.normalize()
    while day <= t_to:
        d = root / f"{day:%Y/%m/%d}"
        if d.is_dir():
            for p in d.glob("*.json.gz"):
                try:
                    ts = pd.Timestamp(f"{day:%Y-%m-%d} {p.name[:2]}:{p.name[2:4]}:{p.name[4:6]}", tz="UTC")
                except ValueError:
                    continue
                if t_from <= ts < t_to:
                    out.append((ts, p))
        day += pd.Timedelta(days=1)
    return sorted(out)


def read_snapshot(path):
    """Aircraft of one snapshot file as [(id, direction)] for the movements only; None if the file is unreadable."""
    try:
        with gzip.open(path, "rt") as f:
            js = json.load(f)
        out = []
        for a in js.get("flights") or []:
            d = runway_direction(a)
            if d is not None:
                out.append((str(a.get("id") or a.get("cs") or len(out)), d))
        return out
    except (OSError, ValueError, EOFError):
        return None


def load(t_from, t_to, root=None):
    """[(time, [(id, direction)])] of the readable snapshots in [t_from, t_to)."""
    out = []
    for ts, p in snapshot_files(t_from, t_to, root):
        m = read_snapshot(p)
        if m is not None:
            out.append((ts, m))
    return out


def count(snaps, t_from, t_to):
    """Aircraft per direction in [t_from, t_to): every aircraft once, with the direction of most of its sightings
    (a tie between its own sightings does not count)."""
    seen = {}
    n = 0
    for ts, movers in snaps:
        if not (t_from <= ts < t_to):
            continue
        n += 1
        for i, d in movers:
            s = seen.setdefault(i, [0, 0])
            s[0 if d == 25 else 1] += 1
    west = sum(1 for w, e in seen.values() if w > e)
    east = sum(1 for w, e in seen.values() if e > w)
    return dict(snapshots=n, west=west, east=east)


def decide(c, share=0.5):
    """25 / 7 if the window is decisive (>= MIN_AIRCRAFT aircraft, one direction above `share`), else None."""
    n = c["west"] + c["east"]
    if n < MIN_AIRCRAFT:
        return None
    if c["west"] > c["east"] and c["west"] >= share * n and c["west"] > 0.5 * n:
        return 25
    if c["east"] > c["west"] and c["east"] >= share * n and c["east"] > 0.5 * n:
        return 7
    return None


def state(issue, radar=None, root=None, snaps=None):
    """Flown direction of the hour [issue, issue + 1 h) as seen before issue + CUTOFF_MIN minutes (module docstring).

    radar: the radar state of the official forecast (fra.predict.flown_state(issue, detail=True): od_now, od_hour),
    used for the carried direction; snaps: preloaded load() output covering [issue - LOOKBACK_H h, issue + cut-off).
    Returns a dict: od (25 / 7 / None), fresh (bool: usable as the state of the issue hour), source ("recent" /
    "hour" / "carried-archive" / "carried-radar" / None), od_hour (start of the hour the direction comes from),
    reason, cutoff_utc, windows (the counts looked at)."""
    t = _utc(issue).floor("h")
    cut = t + pd.Timedelta(minutes=CUTOFF_MIN)
    if snaps is None:
        snaps = load(t - LOOKBACK_H * HOUR, cut, root)
    snaps = [(ts, m) for ts, m in snaps if ts < cut]
    out = dict(od=None, fresh=False, source=None, od_hour=None, reason=None, issue=t.isoformat(),
               cutoff_utc=cut.isoformat(), windows={})
    now = count(snaps, t, cut)
    rec = count(snaps, cut - pd.Timedelta(minutes=RECENT_MIN), cut)
    out["windows"] = dict(recent=rec, hour=now)
    if now["snapshots"] < MIN_SNAPSHOTS_NOW:
        out["reason"] = f"only {now['snapshots']} snapshots in the current hour (need {MIN_SNAPSHOTS_NOW})"
        return out
    od = decide(rec, CLEAR_SHARE)
    if od is not None:
        out.update(od=od, fresh=True, source="recent", od_hour=t.isoformat(), reason="traffic in the last minutes")
        return out
    od = decide(now)
    if od is not None:
        out.update(od=od, fresh=True, source="hour", od_hour=t.isoformat(), reason="traffic in the current hour")
        return out
    # no decisive traffic now: carry the newest established direction, if the archive covers the time since then
    r_od, r_hour = None, None
    if radar and radar.get("od_now") in (25, 7) and radar.get("od_hour") is not None:
        r_od, r_hour = int(radar["od_now"]), _utc(radar["od_hour"])
    covered = True
    for k in range(1, LOOKBACK_H + 1):
        h0 = t - k * HOUR
        if r_hour is not None and r_hour >= h0:      # the radar label of this hour (or a newer one) exists
            if covered:
                out.update(od=r_od, fresh=True, source="carried-radar", od_hour=r_hour.isoformat(),
                           reason="no decisive traffic since the last radar hour with traffic")
            else:
                out["reason"] = "archive gap since the last radar hour with traffic"
            return out
        c = count(snaps, h0, h0 + HOUR)
        out["windows"][f"hour-{k}"] = c
        if c["snapshots"] < MIN_SNAPSHOTS_HOUR:
            covered = False
            continue
        od = decide(c)
        if od is not None:
            if covered:
                out.update(od=od, fresh=True, source="carried-archive", od_hour=h0.isoformat(),
                           reason="no decisive traffic since that hour")
            else:
                out["reason"] = "archive gap since the last hour with traffic"
            return out
    out["reason"] = f"no direction established in the last {LOOKBACK_H} h"
    return out
