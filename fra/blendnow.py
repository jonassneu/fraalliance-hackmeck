"""The blended forecast (fra.blend) started from the direction flown in the issue hour itself.

The official blend knows the flown direction of the radar hour [t-2h, t-1h): the tracks are published about an hour
late (fra.dataset.KNOWN_LAG_H = 2). Live aircraft positions show the direction of the current hour [t, t+1h) by the
time the hourly job runs at t + 30 min (fra.nowstate, read from the archive of ops/opensky_archive.py). This entry
gives the two direction models that newer state and changes nothing else:

    P(OD 25) = W_LOGIT * P_logit0 + (1 - W_LOGIT) * P_decision0          (W_LOGIT as in fra.blend)

    P_logit0     the production logit recipe trained with the state of label hour t (experiments.harness
                 load(lag_h=0)); the od25 model of models["model"]. It is applied to the feature frame of
                 fra.predict.forecast() with od_now (and the two columns derived from it, od_now25 and rule_od25)
                 set to the state of the issue hour.
    P_decision0  the same decision bundle on the same Part B wind paths as the official blend, rolled out from label
                 hour t+1 with the state of hour t (fra.blend.decision_forecast(lag_h=0)).

Runway 18 is exactly the official blend's: the rwy18 model inside models["model"] is the official one, fed with the
radar state as before. The next change comes from the same rule on the new P(OD 25) and the new state.

When the state of the issue hour is not available (fra.nowstate.state()["fresh"] is False: the aircraft archive has a
gap, or the state call fails), the entry returns the official blend unchanged: fra.blend.forecast() with the official
logit models["model_radar"]. now_ok / now_status say which path produced the row; out.attrs["blend"]["now"] holds the
state record. If the decision part fails, the logit of this entry is returned alone, flagged in blend_ok /
blend_status like the official blend does.

Registry entry (fra.archive.load_variants): entry 'fra.blendnow:forecast', models {"model": lag-0 logit model.pkl,
"model_radar": official logit model.pkl, "decision": decision bundle, "library": Part B library manifest}.
Backtest and validation: experiments/nowstate/.
"""

import time
from pathlib import Path

import numpy as np
import pandas as pd

from fra import blend as BL
from fra import nowstate as NS

LAG_H = 0          # the state is the flown direction of label hour t (issue hour)


def _flag(out, ok, status):
    out["now_ok"] = bool(ok)
    out["now_status"] = status
    return out


def _official(issue, variant, models, n_paths, st, why, FP, t0):
    """The official blend, unchanged, with the official logit (the state of the issue hour is not usable)."""
    mr = models.get("model_radar")
    if mr is None:
        raise RuntimeError(f"state of the issue hour not usable ({why}) and no model_radar in the registry entry")
    data0 = FP.DATA
    FP.DATA = Path(mr).parent
    try:
        out, iss, od_now, change = BL.forecast(issue, variant=variant, models=models, n_paths=n_paths)
    finally:
        FP.DATA = data0
    status = f"official blend (radar state): {why}"
    out = _flag(out, False, status)
    out["od_now_radar"] = int(od_now)
    out["state_source"] = "radar"
    info = dict(out.attrs.get("blend") or {})
    info["now"] = dict(ok=False, status=status, lag_h=None, state=st, model_radar=str(mr),
                       seconds_total=round(time.time() - t0, 2))
    out.attrs["blend"] = info
    return out, iss, od_now, change


def forecast(issue=None, variant=None, models=None, n_paths=None):
    """Blended 48 h forecast from the state of the issue hour. Returns what fra.blend.forecast() returns, with the
    same columns plus now_ok, now_status, od_now_radar (the state the official blend uses) and state_source."""
    from fra import predict as FP
    from fra import weather
    from fra.rules import rule_od
    from fra.train import add_rule_features
    t0 = time.time()
    models = dict(models or {})
    iss0 = BL._utc(issue) if issue is not None else pd.Timestamp.now("UTC").floor("h")
    st, why = None, None
    try:
        radar = FP.flown_state(iss0, detail=True)
        st = NS.state(iss0, radar=radar if isinstance(radar, dict) else None)
        if not st["fresh"] or st["od"] not in (25, 7):
            why = st["reason"] or "no direction"
    except Exception as ex:
        why = f"{type(ex).__name__}: {str(ex)[:160]}"
    if why:
        return _official(issue, variant, models, n_paths, st, why, FP, t0)
    od0 = int(st["od"])

    seen = {}
    orig_flown, orig_metar, orig_predict = FP.flown_state, weather.metar, FP.predict

    def flown_spy(*a, **k):                       # what fra.predict saw (no second radar request)
        r = orig_flown(*a, **k)
        if isinstance(r, dict):
            seen["flown"] = r
        return r

    def metar_spy(*a, **k):                       # reuse fra.predict's METAR fetch (no second IEM request)
        r = orig_metar(*a, **k)
        seen["metar"] = r
        return r

    def predict_spy(m, d, tgt):                   # the feature frame and the models fra.predict applied
        seen["X"] = d
        seen.setdefault("models", {})[tgt] = m
        return orig_predict(m, d, tgt)

    FP.flown_state, weather.metar, FP.predict = flown_spy, metar_spy, predict_spy
    try:
        out, iss, od_radar, _ = FP.forecast(None if issue is None else iss0.tz_localize(None).isoformat())
    finally:
        FP.flown_state, weather.metar, FP.predict = orig_flown, orig_metar, orig_predict
    t_logit = time.time() - t0
    if BL._utc(iss) != iss0:
        raise RuntimeError(f"the hour rolled over during the forecast ({iss0} -> {iss})")
    X0 = seen["X"].copy()
    X0["od_now"] = od0
    X0 = add_rule_features(X0)                    # od_now25 and rule_od25 follow the state
    # the (possibly wrapped) fra.predict.predict: the archived feature frame of this forecast is X0
    p_log = np.round(np.asarray(FP.predict(seen["models"]["od25"], X0, "od25"), float), 3)

    out = out.copy()
    out["p_rwy18_open_logit"] = out["p_rwy18_open"]
    out["p_od25"] = p_log
    out["p_od25_logit"] = p_log
    out["p_od25_decision"] = np.nan
    out["od_pred"] = np.where(out["p_od25"] >= 0.5, 25, 7)
    out["od_certainty"] = (np.abs(out["p_od25"] - 0.5) * 2).round(3)
    out["rule_baseline_od"] = rule_od(X0["tw25"].values, start_od=od0)
    change, cinfo = FP.next_change(out["valid_utc"], out["p_od25"].values, od0)
    out["od_now"] = od0
    out["next_change_utc"] = change
    out["p_change_48h"] = round(float(cinfo.get("p_change_48h", np.nan)), 3)
    out["change_window_start"], out["change_window_end"] = cinfo.get("window_start"), cinfo.get("window_end")

    status, info = "ok", {}
    try:
        lib_ref = models.get("library")
        if lib_ref:                               # frozen library inputs (checked against their manifest)
            from fra import fcerror as B
            info["library_files"] = B.use_library_files(lib_ref)
        bundle = models.get("decision") or BL.DECISION_MODEL
        r = BL.decision_forecast(iss0, od0, bundle=bundle, metar=seen.get("metar"), n_paths=n_paths, lag_h=LAG_H)
        info.update(r.pop("info"))
        try:   # did the logit and Part B use the same ECMWF run? (as fra.blend.forecast)
            from fra import dataset as DS
            used = {f.get("user"): f.get("used_init") for f in getattr(DS, "LIVE_FETCHES", [])
                    if f.get("model") == "ecmwf_ifs"}
            if "logit" in used and info.get("ifs_run"):
                info["ifs_run_logit"] = used["logit"]
                info["ifs_same_run"] = bool(used["logit"] and pd.Timestamp(used["logit"]) == pd.Timestamp(info["ifs_run"]))
        except Exception:
            pass
        if not (np.isfinite(r["p25"]).all() and np.isfinite(r["pnc"]).all()):
            raise RuntimeError("decision rollout returned NaN")
        b = out.copy()                            # assembled completely before it replaces the logit output
        p_bl = BL.W_LOGIT * p_log + (1 - BL.W_LOGIT) * r["p25"]
        b["p_od25_decision"] = np.round(r["p25"], 3)
        b["p_od25"] = np.round(p_bl, 3)
        b["od_pred"] = np.where(b["p_od25"] >= 0.5, 25, 7)
        b["od_certainty"] = (np.abs(b["p_od25"] - 0.5) * 2).round(3)
        if BL.RWY18_MODE != "logit":
            raise RuntimeError(f"RWY18_MODE {BL.RWY18_MODE!r}: this entry keeps the official logit Runway 18 only")
        ch, cinfo = BL.next_change(b["valid_utc"], p_bl, od0, pnc=r["pnc"])
        b["next_change_utc"] = ch
        b["p_change_48h"] = round(float(cinfo.get("p_change_48h", np.nan)), 3)
        b["change_window_start"], b["change_window_end"] = cinfo.get("window_start"), cinfo.get("window_end")
        out, change = b, ch
    except Exception as ex:   # never lose the hour: the logit of this entry alone
        status = f"fallback to logit: {type(ex).__name__}: {str(ex)[:200]}"
    out["blend_ok"] = status.startswith("ok")
    out["blend_status"] = status
    now_status = f"ok: state of the issue hour ({st['source']})"
    out = _flag(out, True, now_status)
    out["od_now_radar"] = int(od_radar)
    out["state_source"] = st["source"]
    out.attrs["blend"] = dict(status=status, w_logit=BL.W_LOGIT, rwy18_mode=BL.RWY18_MODE,
                              change_mode=BL.CHANGE_MODE, seconds_logit=round(t_logit, 2),
                              seconds_total=round(time.time() - t0, 2),
                              now=dict(ok=True, status=now_status, lag_h=LAG_H, state=st, od_now_radar=int(od_radar),
                                       radar_od_hour=str((seen.get("flown") or {}).get("od_hour"))), **info)
    return out, iss, od0, change


if __name__ == "__main__":
    # python -m fra.blendnow [ISSUE_UTC]     forecast for the current (or a past) hour, writes nothing
    import sys
    a = sys.argv[1:]
    out, iss, od_now, change = forecast(a[0] if a else None)
    print(out.attrs.get("blend"))
    print(out.iloc[[0, 1, 2, 5, 11, 23, 35, 47]].to_string(index=False))
