"""Out-of-sample look at the logit part of the real-time-state variant on the forecasts issued live in November.

    uv run python experiments/nowstate/nov_logit_check.py [MODEL_PKL]

For every official forecast with an archived feature frame (data/archive/issued/*.features.parquet) since the aircraft
archive started: the issued logit (state = label hour t-2, the official model) against the lag-0 logit (same recipe,
trained on labels until 2026-10-30 only, state = fra.nowstate.state() for the issue hour, with the radar state that
forecast recorded as the carried-direction input). Where the state is not fresh the variant falls back to the issued
logit (intention to treat). Scored against the flown direction (fra.scoring truth). Nothing is fitted or chosen here.

Output: nov_logit_check.json / .csv (per lead and lead group; day-block bootstrap of the paired difference).
"""

import json
import os
import pickle
import sys
from pathlib import Path

for _k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_k, "1")

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from fra import evalkit  # noqa: E402
from fra import nowstate as NS  # noqa: E402
from fra import scoring as S  # noqa: E402
from fra import train as T  # noqa: E402

OUT = Path(__file__).resolve().parent
MODEL = ROOT / "data" / "archive" / "models" / "blend-now" / "model.pkl"
START = pd.Timestamp("2026-11-03 10:00", tz="UTC")
HOUR = pd.Timedelta(hours=1)
LEADS = (1, 2, 3, 6, 12, 24, 48)


def main(model=MODEL):
    with open(model, "rb") as f:
        m0 = pickle.load(f)["od25"]
    lab = S.load_labels()
    last = lab["od"].dropna().index.max()
    snaps = NS.load(START - NS.LOOKBACK_H * HOUR, last + 2 * HOUR)
    parts = []
    for p in sorted(S.ISSUED.glob("forecast_*.json")):
        try:
            meta = json.loads(p.read_text())
        except ValueError:
            continue
        t = pd.Timestamp(meta["issue_utc"])
        fp = p.with_name(p.stem + ".features.parquet")
        csv = p.with_suffix(".csv")
        if t < START or not fp.exists() or not csv.exists() or meta.get("variant") != "blend-v2":
            continue
        X = pd.read_parquet(fp)
        c = pd.read_csv(csv)
        if "p_od25_logit" not in c or len(X) != 48:
            continue
        oh = (meta.get("flown_state") or {}).get("od_hour") or {}
        lo = t - NS.LOOKBACK_H * HOUR
        s = NS.state(t, radar=dict(od_now=oh.get("od"), od_hour=oh.get("hour_start")),
                     snaps=[x for x in snaps if lo <= x[0] < t + HOUR])
        r = pd.DataFrame({"issue": t, "lead": X["lead"].to_numpy(), "valid": pd.to_datetime(X["valid"], utc=True),
                          "p_issued": c["p_od25_logit"].to_numpy(float), "od_official": int(meta["od_now"]),
                          "fresh": bool(s["fresh"]), "od_state": s["od"] if s["fresh"] else np.nan})
        if s["fresh"]:
            X0 = X.copy()
            X0["od_now"] = int(s["od"])
            X0 = T.add_rule_features(X0)          # rule_od25 and od_now25 follow the state
            r["p_now"] = np.round(T.predict(m0, X0, "od25"), 3)
        else:
            r["p_now"] = r["p_issued"]
        parts.append(r)
    d = pd.concat(parts, ignore_index=True)
    d["y"] = (lab["od"].reindex(d["valid"]).to_numpy() == 25).astype(float)
    d.loc[lab["od"].reindex(d["valid"]).isna().to_numpy(), "y"] = np.nan
    d = d[d["y"].notna()].reset_index(drop=True)
    y = d["y"].to_numpy()
    preds = {"now": d["p_now"], "issued": d["p_issued"]}
    pairs = [("now", "issued")]
    kw = dict(block_days=3)
    tab = [evalkit.bootstrap(y, preds, d["valid"], d["lead"], LEADS, pairs, pooled=False, **kw)]
    for name, leads in (("1-3", (1, 2, 3)), ("4-6", (4, 5, 6)), ("6-48", tuple(range(6, 49))), ("1-48", evalkit.ALL_LEADS)):
        x = evalkit.bootstrap(y, preds, d["valid"], d["lead"], leads, pairs, per_lead=False, pooled_id=-1, **kw)
        x["lead"] = name
        tab.append(x)
    tab = pd.concat(tab, ignore_index=True)
    tab.to_csv(OUT / "nov_logit_check.csv", index=False)
    iss = d.drop_duplicates("issue")
    meta = dict(model=str(Path(model).relative_to(ROOT)) if str(model).startswith(str(ROOT)) else str(model),
                issues=int(len(iss)), fresh_issues=int(iss["fresh"].sum()), rows=int(len(d)),
                first_issue=str(d["issue"].min()), last_issue=str(d["issue"].max()),
                state_differs_from_official=int((iss["fresh"] & (iss["od_state"] != iss["od_official"])).sum()))
    (OUT / "nov_logit_check.json").write_text(json.dumps(meta, indent=1))
    pd.set_option("display.width", 200)
    for metric in ("acc", "brier"):
        w = tab[tab["metric"] == metric].pivot(index="method", columns="lead", values="est")
        print(metric, "\n", w[[k for k in list(LEADS) + ["1-3", "4-6", "6-48", "1-48"] if k in w]].round(4).to_string())
    x = tab[tab["method"] == "now - issued"]
    print(x[["metric", "lead", "n", "n_days", "est", "lo", "hi", "p_boot"]].round(4).to_string(index=False))
    print(json.dumps(meta))


if __name__ == "__main__":
    main(*(Path(a) for a in sys.argv[1:2]))
