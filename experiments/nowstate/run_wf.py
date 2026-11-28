"""Long-test walk-forward with the flown state of label hour t-2 (production), t-1 and t (the issue hour itself).

    uv run python experiments/nowstate/run_wf.py

The production data layer knows the flown direction of the hour [t-2h, t-1h) (fra.dataset.KNOWN_LAG_H = 2: the radar
tracks are published about an hour late). Live aircraft positions show the direction of the current hour at once, so
this study asks what the forecast gains when the state comes from label hour t-1 or t instead. Same recipe as the
official forecast in every other respect: production logit (experiments.harness, weekly walk-forward from
2026-06-01), decision model rolled out on 200 Part B wind paths (fra.blend.decision_walk_forward), blend 0.5 / 0.5.
In the backtest the state is the radar label of that hour; the live rule (fra.nowstate) reads it from aircraft
positions, see validate_state.py for how well the two agree.

Output: dec_long.parquet (rollouts per lag), preds_long.parquet (per row: logit / decision / blend per lag),
results.csv (accuracy and Brier per lead with day-block bootstrap CIs, paired differences vs lag 2), results.json.
"""

import os

for _k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_k, "1")

import json  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from fra import blend as BL  # noqa: E402
from fra import evalkit  # noqa: E402

OUT = Path(__file__).resolve().parent
LAGS = (2, 1, 0)
LEADS = (1, 2, 3, 6, 12, 24, 48)
BLOCK_DAYS = 3      # as the live scoring (fra.scoring.BLOCK_DAYS)


def logit_preds():
    from experiments import harness as Hn
    out = {}
    for lag in LAGS:
        d = Hn.load(lag_h=None if lag == 2 else lag)
        z, y, p, ok = Hn.walk_forward(d, "od25", Hn.prod_model("od25"))
        t = z.loc[ok, ["issue", "lead", "valid", "od", "od_now"]].copy()
        t["p_logit"] = p[ok]
        out[lag] = t
        print(f"logit lag {lag}: {len(t)} rows, {t['issue'].nunique()} issues", flush=True)
    return out


def main():
    t0 = time.time()
    lg = logit_preds()
    issues = sorted(set().union(*[set(t["issue"].unique()) for t in lg.values()]))
    cfg = [dict(name=f"lag{lag}", params="DEFAULT", lag_h=lag) for lag in LAGS]
    dec = BL.decision_walk_forward(issues, start=evalkit.TEST_START, configs=cfg, workers=4)
    dec.to_parquet(OUT / "dec_long.parquet")
    t = lg[2].rename(columns={"p_logit": "p_logit_2", "od_now": "od_now_2"})
    for lag in LAGS[1:]:
        t = t.merge(lg[lag][["issue", "lead", "p_logit", "od_now"]].rename(
            columns={"p_logit": f"p_logit_{lag}", "od_now": f"od_now_{lag}"}), on=["issue", "lead"], how="inner")
    for lag in LAGS:
        x = dec[dec["config"] == f"lag{lag}"][["issue", "lead", "p25", "od_now_dec"]].rename(
            columns={"p25": f"p_dec_{lag}", "od_now_dec": f"od0_dec_{lag}"})
        t = t.merge(x, on=["issue", "lead"], how="left")
        t[f"p_blend_{lag}"] = BL.W_LOGIT * t[f"p_logit_{lag}"] + (1 - BL.W_LOGIT) * t[f"p_dec_{lag}"]
    need = [f"p_blend_{lag}" for lag in LAGS]
    n_all = len(t)
    t = t.dropna(subset=need).reset_index(drop=True)
    for lag in LAGS:   # the rollout and the logit must have started from the same flown state
        assert (t[f"od0_dec_{lag}"] == t[f"od_now_{lag}"]).all(), f"state mismatch at lag {lag}"
    t.to_parquet(OUT / "preds_long.parquet")
    y = (t["od"] == 25).astype(float).to_numpy()
    preds, pairs = {}, []
    for part in ("blend", "logit", "dec"):
        for lag in LAGS:
            preds[f"{part}_lag{lag}"] = t[f"p_{part}_{lag}"]
        pairs += [(f"{part}_lag0", f"{part}_lag2"), (f"{part}_lag1", f"{part}_lag2")]
    a = evalkit.bootstrap(y, preds, t["valid"], t["lead"], LEADS, pairs, block_days=BLOCK_DAYS, pooled=False)
    b = evalkit.bootstrap(y, preds, t["valid"], t["lead"], evalkit.ALL_LEADS, pairs, block_days=BLOCK_DAYS,
                          per_lead=False, pooled_id=evalkit.POOLED_ALL)
    c = evalkit.bootstrap(y, preds, t["valid"], t["lead"], (1, 2, 3), pairs, block_days=BLOCK_DAYS,
                          per_lead=False, pooled_id=-3)
    e = evalkit.bootstrap(y, preds, t["valid"], t["lead"], tuple(range(6, 49)), pairs, block_days=BLOCK_DAYS,
                          per_lead=False, pooled_id=-648)
    tab = pd.concat([a, b, c, e], ignore_index=True)
    tab["lead"] = tab["lead"].map({evalkit.POOLED_ALL: "1-48", -3: "1-3", -648: "6-48"}).fillna(tab["lead"])
    tab.to_csv(OUT / "results.csv", index=False)
    meta = dict(rows=int(len(t)), rows_before_dropna=int(n_all), issues=int(t["issue"].nunique()),
                first_issue=str(t["issue"].min()), last_issue=str(t["issue"].max()), lags=list(LAGS),
                n_paths=BL.N_PATHS, w_logit=BL.W_LOGIT, block_days=BLOCK_DAYS, seconds=round(time.time() - t0),
                run_at=pd.Timestamp.now("UTC").isoformat())
    (OUT / "results.json").write_text(json.dumps(meta, indent=1))
    pd.set_option("display.width", 220)
    for metric in ("acc", "brier"):
        w = tab[tab["metric"] == metric].pivot(index="method", columns="lead", values="est")
        print(metric, "\n", w[[c for c in list(LEADS) + ["1-3", "6-48", "1-48"] if c in w]].round(4).to_string())
    d = tab[tab["method"] == "blend_lag0 - blend_lag2"]
    print(d[["metric", "lead", "n", "est", "lo", "hi", "p_boot"]].round(4).to_string(index=False))
    print(json.dumps(meta))


if __name__ == "__main__":
    main()
