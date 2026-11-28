"""Archive the airport forecast (TAF) for Frankfurt -> data/archive/taf/.

    uv run python -m ops.taf_archive            # one fetch (the systemd timer fra-taf.timer runs it every hour)
    uv run python -m ops.taf_archive --summary  # bulletins stored so far

Why: the tower chooses the direction with the airport forecast in view, and at a tailwind of 3-5 kt on 25 the measured
wind alone does not explain the choice (the same wind gave opposite decisions on 7 and 8 Nov 2026). The TAF says what
the forecasters expected for the next hours. No public archive of the EDDF TAF was found (2026-11-05), so it has to be
collected live before that input can be tested. Nothing in the live forecast reads these files.

Source: Aviation Weather Center data API (https://aviationweather.gov/data/api/), one request per call.
Output: data/archive/taf/YYYY-MM.jsonl with one line per NEW bulletin (issue time + raw text not stored before:
routine TAFs every 6 h, amendments and corrections as they come): retrieved_utc, issue_utc, bulletin_utc,
valid_from_utc, valid_to_utc, raw, and the decoded change groups as served (`groups`). data/archive/taf/log.csv
holds one line per call (time, bulletins served, new ones, error).
"""

import csv
import json
import sys
from pathlib import Path

import pandas as pd
import requests

OUT = Path(__file__).resolve().parent.parent / "data" / "archive" / "taf"
LOG = OUT / "log.csv"
API = "https://aviationweather.gov/api/data/taf"
STATION = "EDDF"
UA = {"User-Agent": "fra-od-archive/1.0 (hourly TAF archive, one request per hour)"}
FIELDS = ["retrieved_utc", "served", "new", "error"]


def _iso(x):
    """ISO time (UTC) from the API's ISO strings or epoch seconds; None if missing."""
    if x is None or x == "":
        return None
    t = pd.Timestamp(x, unit="s", tz="UTC") if isinstance(x, (int, float)) else pd.Timestamp(x)
    t = t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")
    return t.isoformat(timespec="seconds")


def record(b, retrieved):
    """One stored line from one served bulletin."""
    return dict(retrieved_utc=retrieved, station=b.get("icaoId"), issue_utc=_iso(b.get("issueTime")),
                bulletin_utc=_iso(b.get("bulletinTime")), valid_from_utc=_iso(b.get("validTimeFrom")),
                valid_to_utc=_iso(b.get("validTimeTo")), raw=(b.get("rawTAF") or "").strip(),
                groups=b.get("fcsts") or [])


def month_file(issue_utc):
    return OUT / f"{pd.Timestamp(issue_utc):%Y-%m}.jsonl"


def stored_keys(path):
    """(issue_utc, raw) of the bulletins already in a month file."""
    keys = set()
    if path.exists():
        for line in path.read_text().splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            keys.add((r.get("issue_utc"), r.get("raw")))
    return keys


def store(bulletins, retrieved):
    """Append the bulletins not stored yet; returns how many were new."""
    new = 0
    for b in bulletins:
        r = record(b, retrieved)
        if not r["raw"] or not r["issue_utc"]:
            continue
        p = month_file(r["issue_utc"])
        if (r["issue_utc"], r["raw"]) in stored_keys(p):
            continue
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a") as f:
            f.write(json.dumps(r, separators=(",", ":")) + "\n")
        new += 1
    return new


def fetch(timeout=(5, 30)):
    r = requests.get(API, params=dict(ids=STATION, format="json"), headers=UA, timeout=timeout)
    r.raise_for_status()
    js = r.json() if r.text.strip() else []
    if not isinstance(js, list):
        raise ValueError(f"unexpected response: {str(js)[:120]}")
    return js


def snapshot():
    now = pd.Timestamp.now("UTC").isoformat(timespec="seconds")
    row = dict(retrieved_utc=now, served=0, new=0, error="")
    try:
        js = fetch()
        row.update(served=len(js), new=store(js, now))
    except (requests.RequestException, ValueError, KeyError, OSError) as ex:
        row["error"] = f"{type(ex).__name__}: {ex}"[:200]
    OUT.mkdir(parents=True, exist_ok=True)
    first = not LOG.exists()
    with open(LOG, "a", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        if first:
            w.writeheader()
        w.writerow(row)
    return row


def summary():
    rows = []
    for p in sorted(OUT.glob("*.jsonl")):
        rows += [json.loads(line) for line in p.read_text().splitlines() if line.strip()]
    if not rows:
        return "no bulletins stored yet"
    d = pd.DataFrame(rows)
    return (f"{len(d)} bulletins, issued {d['issue_utc'].min()} .. {d['issue_utc'].max()}; "
            f"last: {d['raw'].iloc[-1][:120]}")


if __name__ == "__main__":
    if "--summary" in sys.argv[1:]:
        print(summary())
    else:
        print(json.dumps(snapshot()))
