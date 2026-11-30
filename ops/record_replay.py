"""The record before the live job: one ledger row per day, so the page can show how often the forecast was right over
the last 30, 90, 180 or 365 days although live forecasts exist only from 31 Oct 2026.

    uv run python -m ops.record_replay      -> data/archive/record_replay.json   (run once; the live days come from
                                                                                  fra.scoring's daily_flights)

Source: the walk-forward replays of the champion blend (fit and issued with only what was known at each issue hour):
experiments/replication/preds.parquet (issues 12 Aug 2024 - 31 May 2026) and experiments/integration/final_wf_long.parquet
(1 Jun - 30 Oct 2026, the period the blend was designed on). The official forecast is the published prognosis as of the
issue hour, persistence where it has no block (base_prognosis_od25), as in fra.scoring. Each row is weighted by the
radar movements of its valid hour (fra.labels.load_counts with the history), as fra.scoring's flights. Days are local
(Europe/Berlin) days of the valid hour; only days before the first live day are written.

Per day and group ("1", "6", "24", "48" hours ahead and "1-24"): [flights, flights right (ours), flights right (official)].
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from fra import labels

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "archive" / "record_replay.json"
SOURCES = [ROOT / "experiments" / "replication" / "preds.parquet", ROOT / "experiments" / "integration" / "final_wf_long.parquet"]
LIVE_FROM = "2026-10-31"   # the first local day of the live record (data/archive/live_record.json daily)
GROUPS = {"1": (1, 1), "6": (6, 6), "24": (24, 24), "48": (48, 48), "1-24": (1, 24)}


def build():
    cols = ["issue", "lead", "valid", "od", "base_prognosis_od25", "p_blend"]
    f = pd.concat([pd.read_parquet(p, columns=cols) for p in SOURCES]).dropna(subset=["p_blend", "od"])
    c = labels.load_counts(include_history=True)
    f["w"] = (c["west"] + c["east"]).reindex(f["valid"]).fillna(0).to_numpy(dtype=float)
    f["ok"] = (f["p_blend"] >= 0.5) == (f["od"] == 25)
    f["pk"] = (f["base_prognosis_od25"] >= 0.5) == (f["od"] == 25)
    f["day"] = f["valid"].dt.tz_convert("Europe/Berlin").dt.date.astype(str)
    f = f[f["day"] < LIVE_FROM]
    days = []
    for day, g in f.groupby("day"):
        row = {}
        for k, (a, b) in GROUPS.items():
            h = g[g["lead"].between(a, b)]
            w = h["w"].to_numpy()
            row[k] = [int(round(w.sum())), int(round((w * h["ok"]).sum())), int(round((w * h["pk"]).sum()))]
        days.append(dict(date=day, g=row))
    return dict(definition=__doc__.split("\n\n")[2].replace("\n", " "), live_from=LIVE_FROM, days=days)


if __name__ == "__main__":
    rec = build()
    OUT.write_text(json.dumps(rec, separators=(",", ":")))
    d = rec["days"]
    print(f"wrote {OUT}: {len(d)} days, {d[0]['date']} .. {d[-1]['date']}")
