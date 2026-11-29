"""A learned correction of the ECMWF wind to the airport's measured wind (walk-forward), for the 100 m study.

    uv run python experiments/longlead/mos.py fit      # 4-weekly refits -> mos.parquet (out-of-sample u, v per run and lead)
    uv run python experiments/longlead/mos.py verify   # error of the raw and the corrected forecast by hour of day

Target: the hourly METAR wind (fra.fcerror.hourly_obs) as tailwind / crosswind on runway 25. Predictors: what the
ECMWF run says for that hour (10 m and 100 m wind, gusts, temperature, cloud cover, pressure, precipitation, CAPE),
the same wind 3 h before and after, lead, hour of day and season. Every model is trained on runs whose target hours
lie before its block starts; a run is corrected by the model of the block its issue falls in.
"""
import os
import sys
from pathlib import Path

for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(k, "1")

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from fra import fcerror as B  # noqa: E402

DATA = ROOT / "data"
START = pd.Timestamp("2024-08-12", tz="UTC")
END = pd.Timestamp("2026-11-01", tz="UTC")
BLOCK = pd.Timedelta(days=28)
H25 = np.radians(250.0)
LGB = dict(n_estimators=400, learning_rate=0.04, num_leaves=15, min_child_samples=80, subsample=0.8, subsample_freq=1,
           colsample_bytree=0.8, reg_lambda=5.0, n_jobs=8, verbose=-1, random_state=0)
FEATS = ["tw", "xw", "spd", "gust", "tw100", "xw100", "spd100", "shear", "temp", "cloud", "pmsl", "precip", "cape",
         "tw_m3", "tw_p3", "spd_m3", "spd_p3", "temp_m3", "lead", "hod_sin", "hod_cos", "hod", "doy_sin", "doy_cos"]


def rot(u, v):
    """(u, v) -> (tailwind on 25, crosswind): an orthonormal rotation, inverted by unrot."""
    return u * np.sin(H25) + v * np.cos(H25), u * np.cos(H25) - v * np.sin(H25)


def unrot(tw, xw):
    return tw * np.sin(H25) + xw * np.cos(H25), tw * np.cos(H25) - xw * np.sin(H25)


def samples():
    """One row per archived run and lead 0..71: predictors + the observed wind of the valid hour."""
    sfc = pd.concat([pd.read_parquet(DATA / "ifs_runs_backfill.parquet"), pd.read_parquet(DATA / "ifs_runs.parquet")])
    upp = pd.concat([pd.read_parquet(DATA / "ifs_runs_upper_backfill.parquet"),
                     pd.read_parquet(DATA / "ifs_runs_upper.parquet")])
    d = sfc.drop_duplicates(["init", "lead_h"], keep="last").merge(
        upp.drop_duplicates(["init", "lead_h"], keep="last"), on=["init", "valid", "lead_h"], how="left")
    d = d[d["lead_h"] <= 71].sort_values(["init", "lead_h"]).reset_index(drop=True)
    u, v = B.uv_from_sd(d["wind_speed"], d["wind_direction"])
    u1, v1 = B.uv_from_sd(d["wind_speed_100m"], d["wind_direction_100m"])
    d["fu"], d["fv"] = u, v
    d["tw"], d["xw"] = rot(u, v)
    d["tw100"], d["xw100"] = rot(u1, v1)
    d["spd"], d["gust"], d["spd100"] = d["wind_speed"], d["wind_gusts"], d["wind_speed_100m"]
    d["shear"] = d["spd100"] - d["spd"]
    d = d.rename(columns={"temperature": "temp", "cloud_cover": "cloud", "pressure_msl": "pmsl",
                          "precipitation": "precip", "lead_h": "lead"})
    g = d.groupby("init", sort=False)
    for c in ("tw", "spd", "temp"):
        d[c + "_m3"] = g[c].shift(3)
        if c != "temp":
            d[c + "_p3"] = g[c].shift(-3)
    loc = pd.DatetimeIndex(d["valid"]).tz_convert("Europe/Berlin")
    d["hod"] = loc.hour
    d["hod_sin"], d["hod_cos"] = np.sin(2 * np.pi * loc.hour / 24), np.cos(2 * np.pi * loc.hour / 24)
    doy = pd.DatetimeIndex(d["valid"]).day_of_year
    d["doy_sin"], d["doy_cos"] = np.sin(2 * np.pi * doy / 365.25), np.cos(2 * np.pi * doy / 365.25)
    o = B.hourly_obs()
    ot, ox = rot(o["u"].to_numpy(), o["v"].to_numpy())
    o = pd.DataFrame({"o_tw": ot, "o_xw": ox, "o_bad": o["missing"].to_numpy()}, index=o.index)   # interpolated hours are no targets
    d = d.join(o, on="valid")
    return d


def fit():
    import lightgbm as lgb
    d = samples()
    ok = d["o_tw"].notna() & ~d["o_bad"].fillna(True).astype(bool) & d["tw"].notna() & d["tw100"].notna()
    cuts = pd.date_range(START, END, freq=BLOCK)
    out = []
    for k, c in enumerate(cuts):
        nxt = c + BLOCK
        tr = d[ok & (d["valid"] + pd.Timedelta(hours=1) <= c)]
        te = d[(d["init"] >= c - pd.Timedelta(hours=24)) & (d["init"] < nxt)]
        if len(tr) < 5000 or te.empty:
            continue
        p = {}
        for tgt in ("tw", "xw"):                      # learn the correction, not the wind itself
            m = lgb.LGBMRegressor(**LGB).fit(tr[FEATS], tr["o_" + tgt] - tr[tgt])
            p[tgt] = te[tgt].to_numpy() + m.predict(te[FEATS])
        mu, mv = unrot(p["tw"], p["xw"])
        out.append(pd.DataFrame({"block": k, "block_start": c, "init": te["init"].to_numpy(),
                                 "lead": te["lead"].to_numpy(), "valid": te["valid"].to_numpy(),
                                 "u_mos": mu, "v_mos": mv, "u_raw": te["fu"].to_numpy(), "v_raw": te["fv"].to_numpy(),
                                 "gust_raw": te["gust"].to_numpy()}))
        print(f"block {k} from {c.date()}: train {len(tr)} rows, corrected {te['init'].nunique()} runs", flush=True)
    res = pd.concat(out, ignore_index=True)
    res.to_parquet(HERE / "mos.parquet", index=False)
    print("mos.parquet:", len(res), "rows")


def verify():
    m = pd.read_parquet(HERE / "mos.parquet")
    m = m[(m["init"] >= m["block_start"]) & (m["lead"] >= 6)]          # each run once, in its own block
    o = B.hourly_obs()
    m = m.join(o[["u", "v", "missing"]].rename(columns={"u": "ou", "v": "ov"}), on="valid")
    m = m[m["ou"].notna() & ~m["missing"].fillna(True).astype(bool)]          # measured hours only
    tw = lambda u, v: rot(u, v)[0]
    m["e_raw"], m["e_mos"] = tw(m.u_raw, m.v_raw) - tw(m.ou, m.ov), tw(m.u_mos, m.v_mos) - tw(m.ou, m.ov)
    m["o_tw"] = tw(m.ou, m.ov)
    m["s_raw"] = (tw(m.u_raw, m.v_raw) > 2) != (m.o_tw > 2)
    m["s_mos"] = (tw(m.u_mos, m.v_mos) > 2) != (m.o_tw > 2)
    m["hod"] = pd.DatetimeIndex(m["valid"]).tz_convert("Europe/Berlin").hour
    rm = lambda x: float(np.sqrt(np.mean(x ** 2)))
    pd.set_option("display.width", 200)
    print("tailwind on 25, out of sample, run leads 6-71: rmse raw %.2f -> corrected %.2f kt; wrong side of 2 kt: %.3f -> %.3f"
          % (rm(m.e_raw), rm(m.e_mos), m.s_raw.mean(), m.s_mos.mean()))
    g = m.groupby(pd.cut(m["lead"], [5, 17, 29, 41, 53, 71])).apply(
        lambda x: pd.Series(dict(n=len(x), rmse_raw=rm(x.e_raw), rmse_mos=rm(x.e_mos), side_raw=x.s_raw.mean(),
                                 side_mos=x.s_mos.mean())))
    print(g.round(3).to_string())
    g = m.groupby("hod").apply(lambda x: pd.Series(dict(rmse_raw=rm(x.e_raw), rmse_mos=rm(x.e_mos), bias_raw=x.e_raw.mean(),
                                                        bias_mos=x.e_mos.mean(), side_raw=x.s_raw.mean(),
                                                        side_mos=x.s_mos.mean())))
    print(g.round(3).T.to_string())
    g = m.groupby(pd.cut(m["valid"], pd.to_datetime(["2024-08-12", "2025-04-01", "2025-11-01", "2026-06-01", "2026-11-01"], utc=True))).apply(
        lambda x: pd.Series(dict(n=len(x), rmse_raw=rm(x.e_raw), rmse_mos=rm(x.e_mos), side_raw=x.s_raw.mean(),
                                 side_mos=x.s_mos.mean())))
    print(g.round(3).to_string())


if __name__ == "__main__":
    {"fit": fit, "verify": verify}[sys.argv[1]]()
