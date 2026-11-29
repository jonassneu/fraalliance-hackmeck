"""100 m wind in the decision rollout on forecast paths (PLAN.json, registered before any score).

    uv run python experiments/longlead/run.py dec [workers]   # decision rollouts of every arm, all three periods
    uv run python experiments/longlead/run.py score           # tables + verdict of the 100 m question
    uv run python experiments/longlead/run.py ref [workers]   # reference arms: perfect wind, plain ECMWF path
    uv run python experiments/longlead/run.py score_ref
    uv run python experiments/longlead/run.py logit0 [workers]                       # logit with the issue-hour state
    LONGLEAD_LAG=0 LONGLEAD_ARMS=d10,d100i uv run python experiments/longlead/run.py dec 8 dec_lag0.parquet
    uv run python experiments/longlead/run.py ladder          # official design vs night hold / issue-hour state / 100 m

The 100 m wind a rollout may use: for wind hours <= issue the IFS nowcast series (forecast for hour h from the newest
ECMWF run with init <= h - 6 h, so it exists at h); for later hours the 100 m forecast of the as-issued run Part B
uses for that issue. ERA5 is only ever a training input (arm d100e).
"""
import json
import os
import sys
import time
import warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(k, "1")

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from fra import blend as BL  # noqa: E402
from fra import decision as D  # noqa: E402
from fra import evalkit as E  # noqa: E402
from fra import fcerror as B  # noqa: E402
from fra.labels import history_labels  # noqa: E402

DATA = ROOT / "data"
P1 = (pd.Timestamp("2024-08-12", tz="UTC"), pd.Timestamp("2025-11-01", tz="UTC"))
P2 = (pd.Timestamp("2025-11-01", tz="UTC"), pd.Timestamp("2026-06-01", tz="UTC"))
LONG = (pd.Timestamp("2026-06-01", tz="UTC"), pd.Timestamp("2026-11-01", tz="UTC"))
HOUR = pd.Timedelta(hours=1)
H, NLEAD100 = 48, 72
LAG = int(os.environ.get("LONGLEAD_LAG", "2"))      # which label hour the flown state comes from: issue - LAG
WINDOW_D = 365
SEED = 20261129
BUCKETS = [(1, 3), (4, 6), (7, 12), (13, 24), (25, 36), (37, 48)]
ARMS = {"d10": (D.DEFAULT, None), "d100i": (D.DEFAULT_100M, "ifs"), "d100e": (D.DEFAULT_100M, "era5"),
        "u100i": (D.UPPER_100M, "ifs")}
if os.environ.get("LONGLEAD_ARMS"):
    ARMS = {k: ARMS[k] for k in os.environ["LONGLEAD_ARMS"].split(",")}
_G = {}


# ------------------------------------------------------------------------------------------------ 100 m inputs

def upper_runs():
    """{init hour (int, h since epoch): [72, 2] u100, v100 (kt, wind TO)} of every archived ECMWF run."""
    up = pd.concat([pd.read_parquet(DATA / "ifs_runs_upper_backfill.parquet"),
                    pd.read_parquet(DATA / "ifs_runs_upper.parquet")], ignore_index=True)
    up = up.drop_duplicates(["init", "lead_h"], keep="last")
    u, v = D.uv(up["wind_speed_100m"], up["wind_direction_100m"])
    up = up.assign(u=u, v=v, ih=(up["init"].astype("int64") // 3_600_000_000).astype("int64"))
    runs = {}
    for ih, g in up.groupby("ih"):
        a = np.full((NLEAD100, 2), np.nan)
        lead = g["lead_h"].to_numpy()
        ok = (lead >= 0) & (lead < NLEAD100)
        a[lead[ok]] = g[["u", "v"]].to_numpy()[ok]
        runs[int(ih)] = a
    return runs


def nowcast_series(runs):
    """Hourly u100, v100 known AT hour h: the forecast for h from the newest run with init <= h - 6 h."""
    inits = np.array(sorted(runs))
    h0, h1 = inits.min() + 6, inits.max() + NLEAD100 - 1
    hours = np.arange(h0, h1 + 1)
    out = np.full((len(hours), 2), np.nan)
    for j, h in enumerate(hours):
        k = np.searchsorted(inits, h - 6, side="right") - 1
        while k >= 0 and h - inits[k] < NLEAD100:
            val = runs[int(inits[k])][h - inits[k]]
            if np.isfinite(val).all():
                out[j] = val
                break
            k -= 1
    idx = pd.to_datetime(hours * 3600, unit="s", utc=True)
    return pd.DataFrame(out, index=idx, columns=["u100", "v100"])


def issue_100m(runs, init_hour, valid):
    """[len(valid), 2] u100, v100 of the run `init_hour` at the valid times (NaN outside the run)."""
    a = runs.get(int(init_hour))
    out = np.full((len(valid), 2), np.nan)
    if a is None:
        return out
    lead = ((pd.DatetimeIndex(valid).as_unit("ns").asi8 // 3_600_000_000_000) - int(init_hour)).astype(int)
    ok = (lead >= 0) & (lead < NLEAD100)
    out[ok] = a[lead[ok]]
    return out


# ------------------------------------------------------------------------------------------------ rollout

def rollout_many(model, issues, od_now, obs, futures, valids, lag=LAG, chunk=None):
    """fra.blend.rollout_many for a model with any wind channels (model.channels); returns p25 [M, 48]."""
    ch = model.channels
    Hs = H + lag
    M = len(issues)
    chunk = chunk or max(1, 5600 // max(1, futures[0].shape[0]))
    res = np.full((M, H), np.nan)
    for c0 in range(0, M, chunk):
        idx = range(c0, min(M, c0 + chunk))
        Ws, starts, ods, ns = [], [], [], []
        for i in idx:
            start = issues[i] - (lag - 1) * HOUR
            W = D.assemble_paths(obs, start, futures[i][..., :len(ch)], Hs, ch, valid=valids[i], obs_until=issues[i])
            Ws.append(W)
            ns.append(W.shape[0])
            starts += [start] * W.shape[0]
            ods.append(np.full(W.shape[0], od_now[i]))
        W = np.concatenate(Ws)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            Wa = np.concatenate([np.repeat(np.nanmean(w, axis=0, keepdims=True), len(w), axis=0) for w in Ws])
        r = D.rollout_batch(model, np.concatenate(ods), starts, W, Hs, ch, W_ant=Wa)
        off = np.cumsum([0] + ns)
        for j, i in enumerate(idx):
            res[i] = r["p25"][off[j]:off[j + 1], lag:lag + H].mean(axis=0)
    return res


def _init():
    lab = history_labels(gap_rule="confirmed")
    runs = upper_runs()
    now100 = nowcast_series(runs)
    obs_e = D.load_obs()                                   # METAR + ERA5 100 m (training only)
    obs_i = obs_e.drop(columns=["u100", "v100"], errors="ignore").join(now100, how="left")
    obs0 = D.load_obs(fill_gap_h=0).drop(columns=["u100", "v100"], errors="ignore").join(now100, how="left")
    rows = {None: D.transitions(D.features(obs_e.drop(columns=["u100", "v100"], errors="ignore"), lab)),
            "era5": D.transitions(D.features(obs_e, lab)), "ifs": D.transitions(D.features(obs_i, lab))}
    for k in ("era5", "ifs"):
        rows[k] = rows[k][rows[k]["tw25h_0"].notna() & rows[k]["tw25h_n3mean"].notna()
                          & rows[k]["tw25h_p6mean"].notna()]
    _G.update(lab=lab, runs=runs, rows=rows, obs0=obs0, lib=B.load_library())


def _week(job):
    ws, issues = job
    if not _G:
        _init()
    lab, lib, runs = _G["lab"], _G["lib"], _G["runs"]
    models = {}
    for name, (spec, src) in ARMS.items():
        r = _G["rows"][src]
        known = r[(r.index + D.FUT * HOUR <= ws) & (r.index >= ws - pd.Timedelta(days=WINDOW_D))]
        if known["stay"].nunique() < 2 or len(known) < 500:
            continue
        models[name] = D.DecisionModel(**spec).fit(known)
    keep, futs, valids = [], [], []
    for t in issues:
        try:
            P = B.sample_paths(t, n=BL.N_PATHS, lib=lib, seed=BL.SEED)
        except KeyError:
            P = None
        if P is None or not np.isfinite(P.u).all():
            continue
        i = int(lib.index_of([t])[0])
        valid = pd.DatetimeIndex(P.valid)
        ext = valid.append(pd.date_range(valid[-1] + HOUR, periods=D.FUT, freq="h"))   # look-ahead beyond lead 48
        f100 = issue_100m(runs, lib.ifs_init[i], ext)
        f10 = np.stack([P.u, P.v, P.gust], -1)
        f10 = np.concatenate([f10, np.repeat(f10[:, -1:, :], D.FUT, axis=1)], axis=1)   # 10 m: last hour held
        if not np.isfinite(f100[:len(valid)]).all():
            f100[:] = np.nan
        fut = np.concatenate([f10, np.repeat(f100[None], f10.shape[0], axis=0)], axis=-1)
        keep.append(t)
        futs.append(fut)
        valids.append(ext)
    if not keep:
        return None
    od = lab["od"].reindex(pd.DatetimeIndex(keep) - LAG * HOUR).to_numpy()
    ok = np.isin(od, (25.0, 7.0))
    ki = [t for t, k in zip(keep, ok) if k]
    fu = [f for f, k in zip(futs, ok) if k]
    va = [v for v, k in zip(valids, ok) if k]
    df = pd.DataFrame({"issue": np.repeat(pd.DatetimeIndex(ki), H), "lead": np.tile(np.arange(1, H + 1), len(ki))})
    has100 = np.repeat([bool(np.isfinite(f[0, :, 3]).all()) for f in fu], H)
    for name, m in models.items():
        p = rollout_many(m, ki, od[ok], _G["obs0"], fu, va).ravel()
        if len(m.channels) > 3:
            p = np.where(has100, p, np.nan)          # no 100 m forecast for the issue: the arm has no value
        df[f"p_{name}"] = p
    print(f"  week {ws.date()}: {len(ki)} of {len(issues)} issues, arms {list(models)}", flush=True)
    return df


def issues_all():
    a = pd.read_parquet(ROOT / "experiments/replication/preds.parquet", columns=["issue"])["issue"]
    b = pd.read_parquet(ROOT / "experiments/integration/final_wf_long.parquet", columns=["issue"])["issue"]
    return pd.DatetimeIndex(sorted(set(pd.DatetimeIndex(a)) | set(pd.DatetimeIndex(b))))


def run_dec(workers=8, out="dec.parquet"):
    iss = issues_all()
    iss = iss[iss < E.HOLDOUT_START]
    wk = E.test_weeks(iss, None, start=P1[0])
    jobs = [(E.week_start(w, P1[0]), list(iss[wk == w])) for w in sorted(np.unique(wk[wk >= 0]))]
    t0 = time.time()
    _init()                                      # forked into the workers
    with ProcessPoolExecutor(workers) as ex:
        parts = [p for p in ex.map(_week, jobs) if p is not None]
    res = pd.concat(parts, ignore_index=True)
    res.to_parquet(HERE / out, index=False)
    print(f"decision arms: {len(res)} rows, {res['issue'].nunique()} issues in {time.time() - t0:.0f}s")


# -------------------------------------------------------------------------------------------------- scoring

def base_table():
    """issue, lead, valid, od, p_logit, p_dec_base, period for the three periods (rows of the earlier studies)."""
    a = pd.read_parquet(ROOT / "experiments/replication/preds.parquet",
                        columns=["issue", "lead", "valid", "od", "od_now", "p_logit", "p_dec_365",
                                 "base_prognosis_od25"]).rename(columns={"p_dec_365": "p_dec_base"})
    b = pd.read_parquet(ROOT / "experiments/integration/final_wf_long.parquet",
                        columns=["issue", "lead", "valid", "od", "od_now", "p_logit", "p_dec",
                                 "base_prognosis_od25"]).rename(columns={"p_dec": "p_dec_base"})
    t = pd.concat([a, b], ignore_index=True)
    iss, v = pd.DatetimeIndex(t["issue"]), pd.DatetimeIndex(t["valid"])
    per = np.full(len(t), "", dtype=object)
    per[(iss >= P1[0]) & (iss < P1[1]) & (v < P1[1])] = "P1"
    per[(iss >= P2[0]) & (iss < P2[1]) & (v < P2[1])] = "P2"
    per[(iss >= LONG[0]) & (iss < LONG[1]) & (v < LONG[1])] = "LONG"
    t["period"] = per
    return t[(t["period"] != "") & t["od"].isin([25, 7])].reset_index(drop=True)


def paired(d, a, b, y, mask, block_days=3, n_boot=2000, seed=SEED):
    """Paired block bootstrap of accuracy and Brier differences a - b on the rows `mask` (3-day blocks of valid)."""
    m = mask & d[a].notna().to_numpy() & d[b].notna().to_numpy()
    pa, pb, yy = d[a].to_numpy()[m], d[b].to_numpy()[m], y[m]
    da = ((pa >= .5) == (yy > .5)).astype(float) - ((pb >= .5) == (yy > .5)).astype(float)
    db = (pa - yy) ** 2 - (pb - yy) ** 2
    blk = pd.DatetimeIndex(d["valid"].to_numpy()[m]).floor(f"{block_days}D")
    g = pd.DataFrame({"da": da, "db": db, "blk": blk}).groupby("blk").agg(da=("da", "sum"), db=("db", "sum"),
                                                                           n=("da", "size"))
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(g), size=(n_boot, len(g)))
    A, Bm, N = g["da"].to_numpy()[idx].sum(1), g["db"].to_numpy()[idx].sum(1), g["n"].to_numpy()[idx].sum(1)
    q = lambda x: [float(np.percentile(x, 2.5)), float(np.percentile(x, 97.5))]
    return dict(n=int(m.sum()), blocks=int(len(g)), acc=float(g["da"].sum() / g["n"].sum()), acc_ci=q(A / N),
                brier=float(g["db"].sum() / g["n"].sum()), brier_ci=q(Bm / N))


def score(dec="dec.parquet", arms=None, control="d10", tag=""):
    t = base_table().merge(pd.read_parquet(HERE / dec), on=["issue", "lead"], how="left")
    arms = arms or [c[2:] for c in t.columns if c.startswith("p_d") or c.startswith("p_u")]
    arms = [a for a in arms if a not in ("dec_base",) and f"p_{a}" in t]
    for a in arms:
        t[f"b_{a}"] = 0.5 * t["p_logit"] + 0.5 * t[f"p_{a}"]
    y = (t["od"] == 25).astype(float).to_numpy()
    lead = t["lead"].to_numpy()
    common = np.all([t[f"p_{a}"].notna().to_numpy() for a in arms], axis=0) & t["p_logit"].notna().to_numpy()
    rows, out = [], {}
    for per in ("P1", "P2", "LONG"):
        mk = (t["period"] == per).to_numpy() & common
        for kind, pre in (("blend", "b_"), ("decision", "p_")):
            for a in arms:
                p = t[pre + a].to_numpy()
                r = dict(period=per, kind=kind, arm=a, n=int(mk.sum()), acc_all=((p[mk] >= .5) == (y[mk] > .5)).mean(),
                         brier_all=((p[mk] - y[mk]) ** 2).mean())
                for lo, hi in BUCKETS:
                    mm = mk & (lead >= lo) & (lead <= hi)
                    r[f"{lo}-{hi}"] = ((p[mm] >= .5) == (y[mm] > .5)).mean()
                rows.append(r)
        r = dict(period=per, kind="logit", arm="logit", n=int(mk.sum()),
                 acc_all=((t["p_logit"].to_numpy()[mk] >= .5) == (y[mk] > .5)).mean(),
                 brier_all=((t["p_logit"].to_numpy()[mk] - y[mk]) ** 2).mean())
        for lo, hi in BUCKETS:
            mm = mk & (lead >= lo) & (lead <= hi)
            r[f"{lo}-{hi}"] = ((t["p_logit"].to_numpy()[mm] >= .5) == (y[mm] > .5)).mean()
        rows.append(r)
        for a in arms:
            if a == control:
                continue
            out[f"{per}|blend|{a}-{control}|all"] = paired(t, f"b_{a}", f"b_{control}", y, mk)
            out[f"{per}|blend|{a}-{control}|13-48"] = paired(t, f"b_{a}", f"b_{control}", y, mk & (lead >= 13))
            out[f"{per}|blend|{a}-{control}|25-48"] = paired(t, f"b_{a}", f"b_{control}", y, mk & (lead >= 25))
            out[f"{per}|blend|{a}-{control}|1-12"] = paired(t, f"b_{a}", f"b_{control}", y, mk & (lead <= 12))
            out[f"{per}|decision|{a}-{control}|all"] = paired(t, f"p_{a}", f"p_{control}", y, mk)
    tab = pd.DataFrame(rows)
    tab.to_csv(HERE / f"results{tag}.csv", index=False)
    json.dump(out, open(HERE / f"paired{tag}.json", "w"), indent=1)
    pd.set_option("display.width", 250)
    pct = ["acc_all"] + [f"{a}-{b}" for a, b in BUCKETS]
    print(tab.assign(**{c: (100 * tab[c]).round(2) for c in pct}, brier_all=tab["brier_all"].round(4)).to_string(index=False))
    print()
    for k, v in out.items():
        print(f"{k:38s} acc {100 * v['acc']:+.2f} pp [{100 * v['acc_ci'][0]:+.2f}, {100 * v['acc_ci'][1]:+.2f}]   "
              f"Brier {v['brier']:+.4f} [{v['brier_ci'][0]:+.4f}, {v['brier_ci'][1]:+.4f}]   n {v['n']}")
    return tab, out




# ------------------------------------------------------------------------------- reference: perfect / plug-in wind

def _week_ref(job):
    """Reference arms on single wind paths: 'perf' = the observed 10 m wind (+ ERA5 100 m), 'plug' = the as-issued
    ECMWF forecast without Part B (10 m from the Part B library's IFS path, 100 m from the same run)."""
    ws, issues = job
    if not _G:
        _init()
    if "obs_perf" not in _G:
        _G["obs_perf"] = D.load_obs(fill_gap_h=3)          # METAR + ERA5 100 m: what really happened
    lab, lib, runs, obs_perf = _G["lab"], _G["lib"], _G["runs"], _G["obs_perf"]
    models = {}
    for name, (spec, src) in ARMS.items():
        r = _G["rows"][src]
        known = r[(r.index + D.FUT * HOUR <= ws) & (r.index >= ws - pd.Timedelta(days=WINDOW_D))]
        if known["stay"].nunique() >= 2 and len(known) >= 500:
            models[name] = D.DecisionModel(**spec).fit(known)
    keep, perf, plug, valids = [], [], [], []
    for t in issues:
        i = int(lib.index_of([t])[0])
        if i < 0:
            continue
        ext = pd.date_range(t + HOUR, periods=H + D.FUT, freq="h")
        o = obs_perf.reindex(ext)
        a = o[["u", "v", "gust", "u100", "v100"]].to_numpy(float)[None]
        fc = lib.fc["ifs"][i]                              # [49, 3] u, v, gust for leads 0..48
        f10 = np.concatenate([fc[1:], np.repeat(fc[-1:], D.FUT, axis=0)], axis=0)
        b = np.concatenate([f10, issue_100m(runs, lib.ifs_init[i], ext)], axis=1)[None]
        keep.append(t)
        perf.append(a)
        plug.append(b)
        valids.append(ext)
    od = lab["od"].reindex(pd.DatetimeIndex(keep) - LAG * HOUR).to_numpy()
    ok = np.isin(od, (25.0, 7.0))
    ki = [t for t, k in zip(keep, ok) if k]
    va = [v for v, k in zip(valids, ok) if k]
    df = pd.DataFrame({"issue": np.repeat(pd.DatetimeIndex(ki), H), "lead": np.tile(np.arange(1, H + 1), len(ki))})
    for tag, futs, obs in (("perf", perf, obs_perf), ("plug", plug, _G["obs0"])):
        fu = [f for f, k in zip(futs, ok) if k]
        for name, m in models.items():
            good = np.repeat([bool(np.isfinite(f[0, :H, :len(m.channels)]).all()) for f in fu], H)
            p = rollout_many(m, ki, od[ok], obs, fu, va, chunk=400).ravel()
            df[f"p_{tag}_{name}"] = np.where(good, p, np.nan)
    print(f"  ref week {ws.date()}: {len(ki)} issues", flush=True)
    return df


def run_ref(workers=8):
    iss = issues_all()
    iss = iss[iss < E.HOLDOUT_START]
    wk = E.test_weeks(iss, None, start=P1[0])
    jobs = [(E.week_start(w, P1[0]), list(iss[wk == w])) for w in sorted(np.unique(wk[wk >= 0]))]
    t0 = time.time()
    _init()
    with ProcessPoolExecutor(workers) as ex:
        parts = [p for p in ex.map(_week_ref, jobs) if p is not None]
    res = pd.concat(parts, ignore_index=True)
    res.to_parquet(HERE / "ref.parquet", index=False)
    print(f"reference arms: {len(res)} rows in {time.time() - t0:.0f}s")


def score_ref():
    t = base_table().merge(pd.read_parquet(HERE / "dec.parquet"), on=["issue", "lead"], how="left").merge(
        pd.read_parquet(HERE / "ref.parquet"), on=["issue", "lead"], how="left")
    y = (t["od"] == 25).astype(float).to_numpy()
    lead = t["lead"].to_numpy()
    cols = [c for c in t.columns if c.startswith("p_")]
    common = np.all([t[c].notna().to_numpy() for c in cols], axis=0)
    rows = []
    for per in ("P1", "P2", "LONG"):
        mk = (t["period"] == per).to_numpy() & common
        for c in cols + ["blend:d10", "blend:d100i", "blend:perf_d100e"]:
            p = (0.5 * t["p_logit"] + 0.5 * t["p_" + c.split(":")[1]]).to_numpy() if c.startswith("blend:") else t[c].to_numpy()
            r = dict(period=per, arm=c, n=int(mk.sum()), acc_all=100 * ((p[mk] >= .5) == (y[mk] > .5)).mean(),
                     brier_all=((p[mk] - y[mk]) ** 2).mean())
            for lo, hi in BUCKETS:
                mm = mk & (lead >= lo) & (lead <= hi)
                r[f"{lo}-{hi}"] = 100 * ((p[mm] >= .5) == (y[mm] > .5)).mean()
            rows.append(r)
    tab = pd.DataFrame(rows)
    tab.to_csv(HERE / "results_ref.csv", index=False)
    pd.set_option("display.width", 250)
    print(tab.round({"acc_all": 2, "brier_all": 4, **{f"{a}-{b}": 2 for a, b in BUCKETS}}).to_string(index=False))
    return tab


# ------------------------------------------------------------------------- logit with the state of the issue hour

def _logit0_week(w):
    from fra import train as T
    z, wk = _G["z"], _G["wk"]
    ws = E.week_start(w, P1[0])
    te = wk == w
    tr = (z["valid"] + HOUR <= ws).to_numpy()            # the label of hour h is complete at h + 1 h
    m = T.fit(z[tr], "od25", window=120, temperature=True)
    return w, np.flatnonzero(te), T.predict(m, z[te], "od25")


def run_logit0(workers=8):
    """Production logit recipe with od_now = the label of the issue hour (lag 0), weekly walk-forward over all three
    periods on the extended table of experiments/logit25 -> logit0.parquet."""
    from experiments.logit25 import run as L25
    from fra import train as T
    L25._set_clean_labels()
    z = L25.load_table()
    lab = history_labels(gap_rule="confirmed")
    z["od_now"] = lab["od"].reindex(pd.DatetimeIndex(z["issue"])).to_numpy()
    z = z[z["od_now"].isin([25, 7]) & (z["issue"] < E.HOLDOUT_START) & (z["valid"] < E.HOLDOUT_START)]
    z = z.reset_index(drop=True)
    z["known_lag_h"] = 0
    z = T.add_rule_features(z)                           # od_now25 and rule_od25 follow the state
    wk = E.test_weeks(z["issue"], z["valid"], start=P1[0])
    _G.update(z=z, wk=wk)
    p = np.full(len(z), np.nan)
    t0 = time.time()
    with ProcessPoolExecutor(workers) as ex:
        for w, idx, pr in ex.map(_logit0_week, sorted(np.unique(wk[wk >= 0]))):
            p[idx] = pr
    ok = wk >= 0
    out = z.loc[ok, ["issue", "lead", "valid"]].assign(p_logit0=p[ok], od_now0=z.loc[ok, "od_now"]).reset_index(drop=True)
    out.to_parquet(HERE / "logit0.parquet", index=False)
    print(f"logit lag 0: {len(out)} rows, {out['issue'].nunique()} issues in {time.time() - t0:.0f}s")


# ------------------------------------------------------------------------------------- the candidate ladder

def _held(t, col, fallback):
    """fra.nighthold.hold applied forecast by forecast to column `col` (fallback column for a running night)."""
    from fra import nighthold as NH
    out = np.empty(len(t))
    p, fb, valid = t[col].to_numpy(), t[fallback].to_numpy(), pd.DatetimeIndex(t["valid"])
    iss = t["issue"].to_numpy()
    bounds = np.flatnonzero(np.r_[True, iss[1:] != iss[:-1], True])
    for a, b in zip(bounds[:-1], bounds[1:]):
        out[a:b] = NH.hold(valid[a:b], p[a:b], fb[a:b])[0]
    return out


def ladder():
    """The official design against the candidates on the three periods (needs dec.parquet, dec_lag0.parquet and
    logit0.parquet): night hold (fra.nighthold), the state of the issue hour (lag 0) and 100 m wind in the decision arm."""
    from fra import nighthold as NH
    from fra.labels import load_counts
    t = base_table()
    d2 = pd.read_parquet(HERE / "dec.parquet")[["issue", "lead", "p_d10", "p_d100i"]]
    d0 = pd.read_parquet(HERE / "dec_lag0.parquet").rename(columns={"p_d10": "p_d10_0", "p_d100i": "p_d100i_0"})
    l0 = pd.read_parquet(HERE / "logit0.parquet")[["issue", "lead", "p_logit0"]]
    t = t.merge(d2, on=["issue", "lead"], how="left").merge(d0, on=["issue", "lead"], how="left").merge(
        l0, on=["issue", "lead"], how="left")
    need = ["p_logit", "p_d10", "p_d100i", "p_d10_0", "p_d100i_0", "p_logit0"]
    t = t[t[need].notna().all(axis=1)].sort_values(["issue", "lead"]).reset_index(drop=True)
    t["C0"] = 0.5 * t["p_logit"] + 0.5 * t["p_d10"]
    t["C3"] = 0.5 * t["p_logit0"] + 0.5 * t["p_d10_0"]
    t["x100"] = 0.5 * t["p_logit0"] + 0.5 * t["p_d100i_0"]
    t["C1"] = _held(t, "C0", "p_d10")
    t["C3n"] = _held(t, "C3", "p_d10_0")
    t["C4"] = _held(t, "x100", "p_d100i_0")
    names = {"C0": "official design (blend-v2)", "C1": "official + night hold", "C3": "state of the issue hour (blend-now)",
             "C3n": "issue-hour state + night hold (blend-v3)", "C4": "blend-v3 + 100 m wind in the decision arm"}
    y = (t["od"] == 25).astype(float).to_numpy()
    lead = t["lead"].to_numpy()
    c = load_counts(include_history=True)
    w = (c["west"] + c["east"]).reindex(pd.DatetimeIndex(t["valid"])).fillna(0).to_numpy()
    night = NH.night_mask(t["valid"])
    per = {p: (t["period"] == p).to_numpy() for p in ("P1", "P2", "LONG")}
    rows = []
    for k, label in names.items():
        p = t[k].to_numpy()
        hit = ((p >= .5) == (y > .5)).astype(float)
        for pn, m in per.items():
            r = dict(arm=k, what=label, period=pn, n=int(m.sum()), acc_all=100 * hit[m].mean(),
                     brier_all=((p[m] - y[m]) ** 2).mean())
            for lo, hi in BUCKETS:
                r[f"{lo}-{hi}"] = 100 * hit[m & (lead >= lo) & (lead <= hi)].mean()
            for L in (1, 6, 24, 48):
                r[f"L{L}"] = 100 * hit[m & (lead == L)].mean()
            r["night"] = 100 * hit[m & night].mean()
            m24 = m & (lead <= 24)
            r["flights_1-24"] = 100 * (hit[m24] * w[m24]).sum() / w[m24].sum()
            r["flights_1-48"] = 100 * (hit[m] * w[m]).sum() / w[m].sum()
            rows.append(r)
    tab = pd.DataFrame(rows)
    tab.to_csv(HERE / "results_ladder.csv", index=False)
    out = {}
    for a, b in (("C1", "C0"), ("C3", "C0"), ("C3n", "C0"), ("C3n", "C3"), ("C4", "C3n"), ("C4", "C0")):
        for pn, m in per.items():
            for nm, mm in (("all", m), ("1-12", m & (lead <= 12)), ("13-48", m & (lead >= 13)), ("night", m & night),
                           ("day", m & ~night)):
                out[f"{a}-{b}|{pn}|{nm}"] = paired(t, a, b, y, mm)
    json.dump(out, open(HERE / "paired_ladder.json", "w"), indent=1)
    t[["issue", "lead", "valid", "od", "period"] + list(names)].to_parquet(HERE / "ladder.parquet", index=False)
    pd.set_option("display.width", 260)
    num = [c for c in tab.columns if c not in ("arm", "what", "period", "n", "brier_all")]
    for pn in per:
        print(f"\n== {pn} ({int(per[pn].sum())} rows)")
        print(tab[tab.period == pn].drop(columns=["period", "n", "what"]).round({**{c: 2 for c in num}, "brier_all": 4})
              .to_string(index=False))
    print()
    for k, v in out.items():
        if k.split("|")[2] in ("all", "13-48", "night"):
            print(f"{k:22s} acc {100 * v['acc']:+.2f} [{100 * v['acc_ci'][0]:+.2f}, {100 * v['acc_ci'][1]:+.2f}]   "
                  f"Brier {v['brier']:+.4f} [{v['brier_ci'][0]:+.4f}, {v['brier_ci'][1]:+.4f}]")


if __name__ == "__main__":
    cmd = sys.argv[1]
    nw = int(sys.argv[2]) if len(sys.argv) > 2 else 8
    out = sys.argv[3] if len(sys.argv) > 3 else "dec.parquet"
    {"dec": lambda: run_dec(nw, out), "score": score, "ref": lambda: run_ref(nw), "score_ref": score_ref,
     "logit0": lambda: run_logit0(nw), "ladder": ladder}[cmd]()
