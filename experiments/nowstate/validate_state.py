"""How well does the live state rule (fra.nowstate) reproduce the radar label of the issue hour?

    uv run python experiments/nowstate/validate_state.py

For every official forecast issued since the aircraft archive started (3 Nov 2026): the state the rule returns for the
issue hour t, with the radar state that forecast recorded (its .json, flown_state) as the carried-direction input,
against the final label of the hour [t, t+1h) (fra.scoring truth: bridged through the night ban). Same hours: the
state the official forecast used (label hour t-2 as read at issue time). Nothing is tuned here; the rule's constants
were set from the geometry of the airport and the label definition before this ran.

Output: state_validation.json, state_validation.csv (one row per issue hour).
"""

import json
import os
import sys
from pathlib import Path

for _k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_k, "1")

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from fra import nowstate as NS  # noqa: E402
from fra import scoring as S  # noqa: E402

OUT = Path(__file__).resolve().parent
START = pd.Timestamp("2026-11-03 10:00", tz="UTC")
HOUR = pd.Timedelta(hours=1)


def main():
    lab = S.load_labels()
    c = S.load_counts_cached()
    moves = (c["west"] + c["east"])
    last = lab["od"].dropna().index.max()
    snaps = NS.load(START - NS.LOOKBACK_H * HOUR, last + 2 * HOUR)
    print(f"{len(snaps)} snapshots, labels until {last}", flush=True)
    rows = []
    for p in sorted(S.ISSUED.glob("forecast_*.json")):
        try:
            m = json.loads(p.read_text())
        except ValueError:
            continue
        t = pd.Timestamp(m["issue_utc"])
        if t < START or t > last:
            continue
        oh = (m.get("flown_state") or {}).get("od_hour") or {}     # the radar hour the official od_now came from
        radar = dict(od_now=oh.get("od"), od_hour=oh.get("hour_start"))
        lo = t - NS.LOOKBACK_H * HOUR
        s = NS.state(t, radar=radar, snaps=[x for x in snaps if lo <= x[0] < t + HOUR])
        hour_only = NS.decide(s["windows"]["hour"]) if s["windows"]["hour"]["snapshots"] >= NS.MIN_SNAPSHOTS_NOW else None
        rows.append(dict(issue=t, od_state=s["od"], fresh=s["fresh"], source=s["source"] or "none",
                         reason=s["reason"], od_hour=s["od_hour"], hour_majority=hour_only,
                         west_recent=s["windows"]["recent"]["west"], east_recent=s["windows"]["recent"]["east"],
                         west_hour=s["windows"]["hour"]["west"], east_hour=s["windows"]["hour"]["east"],
                         snapshots_hour=s["windows"]["hour"]["snapshots"],
                         od_official=m.get("od_now"), label_t=lab["od"].get(t, np.nan),
                         label_t2=lab["od"].get(t - 2 * HOUR, np.nan), moves_t=moves.get(t, np.nan)))
    d = pd.DataFrame(rows)
    d.to_csv(OUT / "state_validation.csv", index=False)
    v = d[d["label_t"].notna()]
    f = v[v["fresh"]]
    res = dict(issue_hours=int(len(d)), with_label=int(len(v)), fresh=int(len(f)),
               fresh_share=round(len(f) / max(len(v), 1), 4),
               not_fresh_reasons=v.loc[~v["fresh"], "reason"].str.replace(r"\d+ snapshots", "N snapshots", regex=True)
               .value_counts().to_dict(),
               agreement_fresh=round(float((f["od_state"] == f["label_t"]).mean()), 4),
               official_state_same_hours=round(float((f["od_official"] == f["label_t"]).mean()), 4),
               official_state_all_labelled=round(float((v["od_official"] == v["label_t"]).mean()), 4),
               by_source={k: dict(n=int(len(g)), agree=round(float((g["od_state"] == g["label_t"]).mean()), 4),
                                  official=round(float((g["od_official"] == g["label_t"]).mean()), 4))
                          for k, g in f.groupby("source")})
    tr = f[f["moves_t"] >= 4]
    res["traffic_hours"] = dict(n=int(len(tr)), agree=round(float((tr["od_state"] == tr["label_t"]).mean()), 4),
                                official=round(float((tr["od_official"] == tr["label_t"]).mean()), 4))
    ch = f[f["label_t"] != f["od_official"]]    # hours where the official (2 h old) state is no longer the direction
    res["hours_where_official_state_is_stale"] = dict(n=int(len(ch)),
                                                      state_right=int((ch["od_state"] == ch["label_t"]).sum()))
    hm = f[f["hour_majority"].notna()]
    res["current_hour_decisive"] = dict(n=int(len(hm)),
                                        rule=round(float((hm["od_state"] == hm["label_t"]).mean()), 4),
                                        hour_majority_only=round(float((hm["hour_majority"] == hm["label_t"]).mean()), 4))
    res["disagreements"] = [dict(issue=str(r.issue), state=r.od_state, label=r.label_t, source=r.source,
                                 recent=[int(r.west_recent), int(r.east_recent)], hour=[int(r.west_hour), int(r.east_hour)],
                                 radar_moves=None if pd.isna(r.moves_t) else int(r.moves_t))
                            for r in f[f["od_state"] != f["label_t"]].itertuples()]
    (OUT / "state_validation.json").write_text(json.dumps(res, indent=1, default=str))
    print(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main()
