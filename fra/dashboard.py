"""Builds the site: site/index.html (the page is fra.simplepage) from a forecast and what belongs to it.

    uv run python -m fra.dashboard [forecast_csv]      (default: newest data/forecast_*.csv)

payload() collects what the page shows for one forecast: the hourly chances with the ECMWF wind, the direction flown
now and since when, the next change with its window, the official Umwelthaus forecast as published at the issue hour,
typical traffic, the runway geometry for the map (data/scene3d.json) and the live record (fra.scoring).

Live operation (ops/README.md): fra.archive issues a forecast every hour into data/archive/issued/ and rebuilds the
site from it. For issued forecasts the official forecast and the wind come from what fra.archive retrieved at the
issue hour. Until 29 Nov 2026 the site also had a charts page and a 3D view; render() removes their files.
"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from fra import prognosis, scene3d

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SITE = ROOT / "site"
# live operation (fra.archive / fra.scoring / fra.alerts): forecasts issued every hour, the published prognosis and
# the ECMWF wind as retrieved live, and the scored live record
ISSUED = DATA / "archive" / "issued"
PROG_LIVE = DATA / "archive" / "prognosis_live.parquet"
LIVE_RECORD = DATA / "archive" / "live_record.json"
REPLAY = DATA / "archive" / "record_replay.json"   # the days before the live record, replayed (ops.record_replay)


# ---------------------------------------------------------------- data

def newest_forecast():
    files = sorted([*DATA.glob("forecast_*.csv"), *ISSUED.glob("forecast_*.csv")], key=lambda p: p.stat().st_mtime)
    if not files:
        sys.exit("no data/forecast_*.csv found - run `uv run python -m fra.predict` first")
    return files[-1]


def load_forecast(path):
    f = pd.read_csv(path)
    f["valid_utc"] = pd.to_datetime(f["valid_utc"], utc=True)
    f = f.sort_values("valid_utc").reset_index(drop=True)
    if "od_pred" not in f:
        f["od_pred"] = np.where(f["p_od25"] >= 0.5, 25, 7)
    return f


def iso(ts):
    return None if ts is None or pd.isna(ts) else pd.Timestamp(ts).tz_convert("UTC").isoformat()


def flown_od():
    """Flown OD per hour, computed fresh from data/inaa_counts.csv (incl. the forward hours fra.archive appends);
    falls back to data/labels.parquet."""
    try:
        from fra.labels import load_counts, to_labels
        return to_labels(load_counts())["od"]
    except Exception:
        p = DATA / "labels.parquet"
        return pd.read_parquet(p)["od"] if p.exists() else None


def in_use_since(issue, od_now):
    """Start of the current flown operating direction (INAA radar labels), None if the labels are stale."""
    lab = flown_od()
    if lab is None:
        return None
    lab = lab.dropna()
    lab = lab[lab.index <= issue]
    if lab.empty or issue - lab.index[-1] > pd.Timedelta(hours=12):
        return None
    other = lab[lab != od_now]
    return other.index[-1] + pd.Timedelta(hours=1) if len(other) else lab.index[0]


def next_change(f, od_now):
    """(time, window start, window end, probability of a change within 48 h) from the forecast CSV.

    Older forecast files lack the change-time columns: fall back to the first sustained crossing of P = 0.5."""
    row = f.iloc[0]
    if "next_change_utc" in f:
        t = pd.to_datetime(row["next_change_utc"], utc=True) if pd.notna(row["next_change_utc"]) else None
        ws = pd.to_datetime(row["change_window_start"], utc=True) if pd.notna(row.get("change_window_start")) else t
        we = pd.to_datetime(row["change_window_end"], utc=True) if pd.notna(row.get("change_window_end")) else t
        p = float(row["p_change_48h"]) if pd.notna(row.get("p_change_48h")) else None
        return t, ws, we, p
    other = f["p_od25"].values if od_now == 7 else 1 - f["p_od25"].values
    sm = pd.Series(other).rolling(3, center=True, min_periods=1).mean().values
    flip = (sm >= 0.5) & (np.append(sm[1:], 0) >= 0.5)
    if not flip.any():
        return None, None, None, float(other.max())
    i = int(np.argmax(flip))
    t = f["valid_utc"].iloc[i]
    return t, t - pd.Timedelta(hours=1), t + pd.Timedelta(hours=1), float(sm[i:i + 6].mean())


INTEGRATION = ROOT / "experiments" / "integration"   # walk-forward backtest of the blended forecast (fra.blend)


def official_kind():
    """'blend' if the registry champion (the official forecast) is the blended forecast (fra.blend), else 'logit'."""
    try:
        reg = json.loads((DATA / "archive" / "variants.json").read_text())
        ch = next(v for v in reg.get("variants", []) if v.get("role") == "champion" and v.get("enabled", True))
        return "blend" if str(ch.get("entry", "")).startswith("fra.blend:") else "logit"
    except Exception:
        return "logit"


def blend_backtest(r4):
    """OD rows (leads 1/6/24/48) and next-change numbers of the blended forecast on the long walk-forward test
    (experiments/integration/final_eval_od.csv, final_wf_long.parquet, nextchange_results.json); None if missing."""
    try:
        t = pd.read_csv(INTEGRATION / "final_eval_od.csv")
        t = t[(t["period"] == "long") & (t["metric"] == "acc")]
        try:  # changed hours per lead (only for the hover text; the large prediction table is not committed)
            wf = pd.read_parquet(INTEGRATION / "final_wf_long.parquet", columns=["lead", "od", "od_now", "p_blend"])
            wf = wf[wf["p_blend"].notna()]
        except Exception:
            wf = None
        g = lambda L, m: t[(t["lead"] == L) & (t["method"] == m)]
        rows = []
        for L in (1, 6, 24, 48):
            if g(L, "blend").empty:
                return None
            w = wf[wf["lead"] == L] if wf is not None else None
            rows.append(dict(lead=L, acc=r4(g(L, "blend")["est"].iloc[0]), rule=r4(g(L, "rules")["est"].iloc[0]),
                             prog=r4(g(L, "prognosis")["est"].iloc[0]), pers=r4(g(L, "persistence")["est"].iloc[0]),
                             n=int(g(L, "blend")["n"].iloc[0]),
                             changed=None if w is None else int((w["od"] != w["od_now"]).sum())))
        nc = json.loads((INTEGRATION / "nextchange_results.json").read_text())
        m = {x["method"]: x for x in nc["methods"]}
        pick = {"model": "blend: hysteresis rule, nested", "rule": "official rules", "prog": "published prognosis"}
        sw = None
        if all(v in m for v in pick.values()):
            sw = {k: dict(hit=r4(m[v]["hit_rate"]), mae=r4(m[v]["timing_mae_h"]), fa=int(m[v]["false_alarm"]),
                          acc=r4(m[v]["event_acc"])) for k, v in pick.items()}
            sw["n"], sw["changes"] = int(m[pick["model"]]["n_issues"]), int(m[pick["model"]]["n_actual_change"])
        return rows, sw
    except Exception:
        return None


def test_info(kind):
    """How the backtest was made, for the honest framing on the site: the long walk-forward test (period, days,
    forecasts per lead), the pooled Brier(1,6,24,48) of the official forecast vs the logistic model alone and the
    published prognosis with 95 % day-block bootstrap CIs, the part before 2026-09-15, and the locked live holdout.
    Blend: experiments/integration/final_eval_od.csv; logit: data/eval_long_ci.csv + data/train_meta.json.
    None if the files are missing."""
    try:
        meta = json.loads((DATA / "train_meta.json").read_text()) if (DATA / "train_meta.json").exists() else {}
        out = dict(kind=kind, start=meta.get("test_start", "2026-06-01"), selection=meta.get("selection_start", "2026-09-15"),
                   holdout=meta.get("holdout_start", "2026-11-01"), verdict="2026-12-01", verdict_weeks=4)
        try:  # the pre-registered first verdict of the holdout (4 weeks of issue times, evaluated after their labels)
            pre = json.loads((INTEGRATION / "preregistration.json").read_text())
            pw = pre["analysis"]["primary_window"]
            out["verdict"] = str(pw["evaluate_after_utc"])[:10]
            out["verdict_weeks"] = round((pd.Timestamp(pw["issue_to_utc"]) - pd.Timestamp(pw["issue_from_utc"])).days / 7)
        except Exception:
            pass
        r = lambda v: None if v is None or pd.isna(v) else round(float(v), 4)
        if kind == "blend":
            t = pd.read_csv(INTEGRATION / "final_eval_od.csv")
            get = lambda per, met, L, m: t[(t["period"] == per) & (t["metric"] == met) & (t["lead"] == L) & (t["method"] == m)]
            one = get("long", "acc", 1, "blend").iloc[0]
            ci = lambda per, m: [r(x) for x in get(per, "brier", 0, m)[["est", "lo", "hi"]].iloc[0]]
            out.update(days=int(one["n_days"]), n=int(one["n"]), brier=ci("long", "blend"), brier_logit=ci("long", "logit"),
                       brier_prog=ci("long", "prognosis"), brier_diff=ci("long", "blend - logit"),
                       pre=dict(days=int(get("pre_sep15_part", "acc", 1, "blend")["n_days"].iloc[0]),
                                acc24=r(get("pre_sep15_part", "acc", 24, "blend")["est"].iloc[0]),
                                acc24_logit=r(get("pre_sep15_part", "acc", 24, "logit")["est"].iloc[0]),
                                acc24_prog=r(get("pre_sep15_part", "acc", 24, "prognosis")["est"].iloc[0]),
                                brier=ci("pre_sep15_part", "blend"), brier_logit=ci("pre_sep15_part", "logit")))
        else:
            t = pd.read_csv(DATA / "eval_long_ci.csv")
            t = t[(t["target"] == "od25") & (t["rows"] == "all")]
            one = t[(t["metric"] == "acc") & (t["lead"] == 1) & (t["method"] == "model")].iloc[0]
            b = t[(t["metric"] == "brier") & (t["lead"] == 0) & (t["method"] == "model")]
            out.update(days=int(one["n_days"]), n=int(one["n"]),
                       brier=[r(x) for x in b[["est", "lo", "hi"]].iloc[0]] if len(b) else None)
        return out
    except Exception:
        return None


def quality():
    """Walk-forward backtest of the OFFICIAL forecast for the site: the blend's (fra.blend, experiments/integration)
    when the registry champion is the blend, else the logit's (data/eval.csv, data/changetime_eval.csv). RWY 18 is
    the logit's in both cases (the blend takes P(RWY 18 open) from the logit). These are walk-forward numbers (each
    week forecast by models fitted only on earlier data), but the design was chosen on the same weeks; the independent
    test is the live record from 1 Nov 2026 (kind / honest in the output)."""
    p = DATA / "eval.csv"
    if not p.exists():
        return None
    ev = pd.read_csv(p)
    r4 = lambda v: None if pd.isna(v) else round(float(v), 4)
    out = {}
    for target in ("od25", "rwy18"):
        rows = ev[ev["target"] == target].sort_values("lead_h")
        out[target] = [dict(lead=int(r.lead_h), acc=r4(r.model_acc), rule=r4(r.rule_acc), prog=r4(r.prognosis_acc),
                            pers=r4(r.persistence_acc), n=int(r.n), changed=int(r.n_changed)) for r in rows.itertuples()]
    meta = DATA / "train_meta.json"
    out["test"] = json.loads(meta.read_text()).get("label_kind", "") if meta.exists() else ""
    out["kind"] = "logit"
    bb = blend_backtest(r4) if official_kind() == "blend" else None
    if bb is not None:
        out["od25"], out["kind"] = bb[0], "blend"
    out["test_info"] = test_info(out["kind"])
    if bb is not None:
        if bb[1] is not None:
            out["switch"] = bb[1]
            return out
    ct = DATA / "changetime_eval.csv"  # next-change timing, walk-forward (fra.changetime)
    if ct.exists():
        c = pd.read_csv(ct).set_index("method")
        pick = {"model": "model (nested-tuned rule)", "rule": "official rules (rule_od25)",
                "prog": "published prognosis (main >= 0.5)"}
        if all(v in c.index for v in pick.values()):
            out["switch"] = {k: dict(hit=r4(c.at[v, "hit_rate"]), mae=r4(c.at[v, "timing_mae_h"]),
                                     fa=int(c.at[v, "false_alarm"]), acc=r4(c.at[v, "event_acc"]))
                             for k, v in pick.items()}
            out["switch"]["n"] = int(c.at[pick["model"], "n_issues"])
            out["switch"]["changes"] = int(c.at[pick["model"], "n_actual_change"])
    return out


def published_prognosis(issue, valid):
    """Umwelthaus OD prognosis as published at the issue time (latest archived as-of <= issue, at most 3 h old):
    P(west) per valid hour (1 = OD 25, 0 = OD 07, 0.5 = mixed) and the stated probability. None if unavailable.
    Sources: data/prognosis.parquet (history) and data/archive/prognosis_live.parquet (fetched hourly by fra.archive)."""
    parts = []
    for p in (prognosis.ARCHIVE, PROG_LIVE):
        try:
            a = pd.read_parquet(p, columns=["asof", "kind", "start", "state", "prob"])
            parts.append(a[a["asof"] <= issue])
        except Exception:
            pass
    if not parts:
        return None
    arch = pd.concat(parts, ignore_index=True).drop_duplicates(["asof", "kind", "start"], keep="last")
    asof = arch["asof"].max()
    if pd.isna(asof) or issue - asof > pd.Timedelta(hours=3):
        return None
    leads = [int(round((v - asof) / pd.Timedelta(hours=1))) for v in valid]
    f = prognosis.features(pd.DatetimeIndex([asof]), leads, arch[arch["asof"] == asof]).set_index("lead")
    return dict(asof=asof, west=[f.at[l, "prog_main_west"] for l in leads], prob=[f.at[l, "prog_main_prob"] for l in leads])


def traffic():
    """Typical movements per local hour and the share of departures on Runway 18 (INAA radar counts)."""
    try:
        from fra.live import hourly_profile
        prof, _ = hourly_profile()
        # share of departures on Runway 18 from the case briefing (6 of 10); the radar estimate (share18) is rougher
        return dict(perHour=[round(float(prof.get(h, 0))) for h in range(24)], share18=0.6)
    except Exception:
        return None


def run_hours(path):
    """scene3d.forecast_payload (hourly p25 / p18 / od / rule + ECMWF IFS wind from data/ifs_runs.parquet). For live
    forecasts that archive is older than usual (> 12 h before the issue), so the wind is taken from the live ECMWF IFS
    forecast fra.archive retrieved at the issue hour instead (display only, the model fetches its own inputs)."""
    run = scene3d.forecast_payload(Path(path))
    issue = pd.Timestamp(run["issue"])
    init = pd.to_datetime(run.get("wind_init"), utc=True, errors="coerce")
    if pd.notna(init) and init >= issue - pd.Timedelta(hours=12):
        return run
    try:
        from fra.archive import latest_live_wind
        w = latest_live_wind(issue)
    except Exception:
        w = None
    if w is None:
        return run
    for h in run["hours"]:
        t = pd.Timestamp(h["t"])
        if t in w.index and pd.notna(w.at[t, "wind_speed"]):
            h.update(wd=round(float(w.at[t, "wind_direction"])), ws=round(float(w.at[t, "wind_speed"]), 1),
                     wg=round(float(w.at[t, "wind_gusts"]), 1))
    run["wind_init"] = w.attrs.get("init")
    return run


def alerts_for(path):
    """Planning alerts for this forecast, evaluated now (fra.alerts, same thresholds as site/alerts.json): alerts,
    stale flag (forecast older than fra.alerts.STALE_H: no alerts from it) and the stale message."""
    try:
        from fra import alerts
        rec = alerts.compute(path)
        return dict(alerts=rec["alerts"], stale=bool(rec.get("stale")), message=rec.get("message"), issue=rec.get("issue"))
    except Exception as e:
        print(f"alerts unavailable: {e}")
        return dict(alerts=[], stale=False, message=None, issue=None)


def live_record():
    """Compact live record for the page (fra.scoring -> data/archive/live_record.json): the line under the outlook
    and the accuracy detail view quote `flights` (flights in the next 24 h / 25-48 h with the direction forecast
    right); 'collecting' until the first issued forecasts can be scored."""
    try:
        rec = json.loads(LIVE_RECORD.read_text())
    except Exception:
        first = sorted(ISSUED.glob("forecast_*.csv"))
        start = pd.to_datetime(first[0].stem[9:], format="%Y%m%dT%H", utc=True) if first else None
        return dict(status="collecting", start=iso(start), windows={})
    keys = ("name", "n_issues", "n_scored_issues", "first_issue", "last_issue", "od", "switch", "coverage", "flights")
    return dict({k: rec.get(k) for k in ("status", "start", "labels_until", "n_forecasts", "generated", "rolling_days",
                                         "holdout_from")},
                windows={k: {kk: w.get(kk) for kk in keys} for k, w in rec.get("windows", {}).items()},
                ledger=ledger(rec.get("daily_flights")))


def ledger(live_days):
    """Day rows [{date, g: {group: [flights, right, official right]}, replay}] for the page's 30 / 90 / 180 / 365-day
    record: the replayed days before the live record (data/archive/record_replay.json, ops.record_replay) and then
    the live days (fra.scoring daily_flights). [] when neither is there."""
    live = [dict(d, replay=False) for d in live_days or []]
    try:
        rep = json.loads(REPLAY.read_text())["days"]
    except Exception:
        rep = []
    first = live[0]["date"] if live else "9999"
    return [dict(d, replay=True) for d in rep if d["date"] < first] + live


def map_geo():
    """Runway centre lines (end points) and the airport outline for the 2D paths map, in metres east / north of the
    aerodrome reference point (data/scene3d.json, OSM). None without the cache."""
    try:
        g = json.loads((DATA / "scene3d.json").read_text())
    except Exception:
        return None
    rws = [dict(ref=r["ref"], a=r["p"][0], b=r["p"][-1]) for r in g.get("runways", [])]
    ring = (g.get("aerodrome") or [[]])[0]
    return dict(runways=rws, area=[[round(x, -1), round(y, -1)] for x, y in ring[::4]])


def official_windows(hours, change_t=None, gap_h=2):
    """The hours where the published INAA prognosis disagrees with ours, as windows [start, end) (end = the first hour
    after the window, the one convention for the tag and its tooltip). An hour counts when INAA says the other
    direction (west >= 0.75 or <= 0.25 against our od), or "change possible" (0.25 < west < 0.75) while we are >= 90 %
    sure, except within 3 h of our own predicted switch. Windows separated by <= gap_h hours are merged. Computed once
    here, so every reader of the payload shows the same windows."""
    ts = [pd.Timestamp(h["t"]) for h in hours]
    ci = None if change_t is None else min(range(len(ts)), key=lambda i: abs((ts[i] - pd.Timestamp(change_t)).total_seconds()))
    idx = []
    for i, h in enumerate(hours):
        if "pg" not in h:
            continue
        w = h["pg"]
        s = 25 if w >= 0.75 else 7 if w <= 0.25 else 0
        sure = max(h["p25"], 1 - h["p25"]) >= 0.9
        if (s and s != h["od"]) or (s == 0 and sure and (ci is None or abs(i - ci) > 3)):
            idx.append(i)
    wins = []
    for i in idx:
        if wins and i - wins[-1][1] <= gap_h + 1:
            wins[-1][1] = i
        else:
            wins.append([i, i])
    return [dict(start=iso(ts[a]), end=iso(ts[b] + pd.Timedelta(hours=1)),
                 kind="possible" if any(0.25 < hours[k]["pg"] < 0.75 for k in range(a, b + 1) if "pg" in hours[k]) else "switch")
            for a, b in wins]


def payload(path):
    f = load_forecast(path)
    run = run_hours(path)  # hourly p25 / p18 / od / rule + ECMWF IFS wind
    issue = pd.Timestamp(run["issue"])
    od_now = int(f["od_now"].iloc[0]) if "od_now" in f and pd.notna(f["od_now"].iloc[0]) else int(f["od_pred"].iloc[0])
    t, ws, we, p_change = next_change(f, od_now)
    p6 = f["p_od25"].values[:6]
    conf6 = np.maximum(p6, 1 - p6).mean()  # how sure the model is about the direction it predicts
    hours = run["hours"]
    if t is not None:  # the switch time is the first forecast hour in the other direction: the hour the page shows
        flip = next((h for h in hours if pd.Timestamp(h["t"]) >= issue.floor("h") and h["od"] != od_now), None)
        if flip is not None:
            t = pd.Timestamp(flip["t"])
    pg = published_prognosis(issue, [pd.Timestamp(h["t"]) for h in hours])
    al = alerts_for(path)
    if pg:
        for h, w, pr in zip(hours, pg["west"], pg["prob"]):
            if pd.notna(w):
                h["pg"], h["pgp"] = round(float(w), 2), round(float(pr), 2)
    return dict(run=Path(path).name, issue=iso(issue), wind_init=iso(pd.Timestamp(run["wind_init"]))
                if run.get("wind_init") else None, generated=iso(pd.Timestamp.now("UTC")),
                od_now=od_now, since=iso(in_use_since(issue, od_now)), conf6=round(float(conf6), 3),
                change=None if t is None else dict(t=iso(t), start=iso(ws), end=iso(we)), p_change=p_change,
                hours=hours, pgwin=official_windows(hours, t), quality=quality(), prog_asof=iso(pg["asof"]) if pg else None, traffic=traffic(),
                alerts=al["alerts"], alerts_stale=al["stale"], alerts_msg=al["message"], alerts_issue=al["issue"],
                live=live_record(), geo=map_geo())


# ---------------------------------------------------------------- the page

def write_atomic(path, text):
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)  # a browser polling the site never reads a half-written page


OLD_PAGES = ("charts.html", "airport3d.html", "model.html", "live.json")   # the site before 29 Nov 2026; an updated installation drops them


def render(path):
    """site/index.html, the one page of the site (fra.simplepage), from the forecast CSV at `path`."""
    path = Path(path)
    d = payload(path)
    SITE.mkdir(exist_ok=True)
    from fra import simplepage
    out = SITE / "index.html"
    write_atomic(out, simplepage.page(d))
    og = ROOT / "assets" / "screenshots" / "start-desktop.png"
    if og.exists():  # the share image, next to the page so a relative og:image works wherever site/ is served
        (SITE / "og.png").write_bytes(og.read_bytes())
    for name in OLD_PAGES:
        (SITE / name).unlink(missing_ok=True)
    return out, d


if __name__ == "__main__":
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else newest_forecast()
    out, d = render(src)
    ch = "none within 48 h" if d["change"] is None else d["change"]["t"]
    print(f"wrote {out} from {src.name} (issued {d['issue']}, OD {d['od_now']:02d}, next change: {ch})")
