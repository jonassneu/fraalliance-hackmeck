"""Side check: when the published prognosis of the issue hour is missing, would the newest one of the last 6 h help?

    uv run python experiments/nowstate/prognosis_carry.py

About one issue hour in nine has no prognosis snapshot (the endpoint answers without periods, mostly 00-04 UTC); the
forecast is then issued with the prognosis features at 0. For those official forecasts with an archived feature
frame: the issued logit against the same official logit with the prognosis features of the newest snapshot taken at
most MAX_AGE_H hours earlier (its 8 h blocks are absolute times, so they are simply read at the new valid times).
Scored against the flown direction. A measurement only; nothing in the forecast uses it.

Output: prognosis_carry.json.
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
from fra import prognosis as P  # noqa: E402
from fra import scoring as S  # noqa: E402
from fra import train as T  # noqa: E402

OUT = Path(__file__).resolve().parent
MODEL = ROOT / "data" / "archive" / "models" / "blend-v2" / "model.pkl"
MAX_AGE_H = 6
HOUR = pd.Timedelta(hours=1)


def main():
    with open(MODEL, "rb") as f:
        m = pickle.load(f)["od25"]
    lab = S.load_labels()
    arch = pd.read_parquet(S.PROG_LIVE)
    asofs = pd.DatetimeIndex(sorted(arch["asof"].unique()))
    parts, n_missing, n_carried = [], 0, 0
    for p in sorted(S.ISSUED.glob("forecast_*.features.parquet")):
        X = pd.read_parquet(p)
        t = pd.Timestamp(X["issue"].iloc[0])
        t = t.tz_localize("UTC") if t.tzinfo is None else t
        if t < S.HOLDOUT_FROM or len(X) != 48 or X["prog_main_west"].notna().any():
            continue
        n_missing += 1
        prev = asofs[(asofs < t) & (asofs >= t - MAX_AGE_H * HOUR)]
        if not len(prev):
            continue
        n_carried += 1
        rows = arch[arch["asof"] == prev[-1]].assign(asof=t)
        f = P.features(pd.DatetimeIndex([t]), list(X["lead"]), rows).set_index("lead")
        X1 = X.copy()
        for c in ("prog_signed", "prog_alt_signed", "prog_main_west"):
            X1[c] = f[c].reindex(X1["lead"]).to_numpy()
        X1 = T.add_rule_features(X1)
        parts.append(pd.DataFrame({"issue": t, "lead": X["lead"].to_numpy(), "valid": pd.to_datetime(X["valid"], utc=True),
                                   "p_issued": T.predict(m, X, "od25"), "p_carried": T.predict(m, X1, "od25"),
                                   "age_h": (t - prev[-1]) / HOUR}))
    d = pd.concat(parts, ignore_index=True)
    y = lab["od"].reindex(d["valid"]).to_numpy()
    d = d[~pd.isna(y)].assign(y=(y[~pd.isna(y)] == 25).astype(float)).reset_index(drop=True)
    preds = {"carried": d["p_carried"], "issued": d["p_issued"]}
    tab = evalkit.bootstrap(d["y"].to_numpy(), preds, d["valid"], d["lead"], evalkit.ALL_LEADS, [("carried", "issued")],
                            block_days=3, per_lead=False, pooled_id=-1)
    res = dict(holdout_issues_without_prognosis=n_missing, with_a_snapshot_in_the_last_6h=n_carried,
               scored_rows=int(len(d)), mean_age_h=round(float(d.drop_duplicates("issue")["age_h"].mean()), 2),
               logit_all_leads={f"{r.metric}|{r.method}": dict(est=round(r.est, 4), lo=round(r.lo, 4), hi=round(r.hi, 4),
                                                              p=None if pd.isna(r.p_boot) else round(r.p_boot, 3))
                                for r in tab.itertuples()},
               n_days=int(tab["n_days"].iloc[0]) if len(tab) else 0,
               note="logit part only; in the blend the effect is halved (the decision model does not use the prognosis)")
    (OUT / "prognosis_carry.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
