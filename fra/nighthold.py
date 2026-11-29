"""Night ban: the forecast for the hours without traffic is the forecast for the last evening hour.

Between 23:00 and 05:00 local time almost nothing flies, so the flown direction of those hours is by definition the
direction of the last evening hour, carried through the night (fra.labels.to_labels: the night-ban bridge;
fra.decision.NIGHT_LOCAL). A change of direction during the night shows in the first hour of traffic, 05:00.
The decision model already keeps the state frozen through the night; the logistic model does not know this and moves
with the forecast wind hour by hour, so the blended probability drifts during hours in which the label cannot change.

    hold(valid, p, fallback)   -> (p held, where each value comes from)
    forecast(...)              registry entry: fra.blendnow.forecast() with the hold applied to P(OD 25)

Rule: every night hour (local 23, 0, 1, 2, 3, 4) takes P(OD 25) of the last hour before its night that is in the
same forecast (the 22:00 hour). A night that is already running at the issue time has no such hour in the forecast;
its hours take `fallback` (the decision model's value, which starts from the flown state and stays frozen until
05:00), or stay as they are when there is none.

Measured on issued-as-if forecasts of 2024-08 .. 2026-10 (experiments/longlead/REPORT.md): Brier over all leads
-0.0015 [-0.0025, -0.0005], -0.0010 [-0.0025, +0.0004] and -0.0021 [-0.0036, -0.0008] on the three test periods,
accuracy +0.1 / +0.1 / +0.3 points. Found after looking at those periods, so the live comparison decides.
"""

import numpy as np
import pandas as pd

from fra import decision as D

EVENING, STATE, KEPT = "evening", "state", "kept"


def night_mask(valid):
    """True for the valid hours inside the night ban (local hour in fra.decision.NIGHT_LOCAL)."""
    t = pd.DatetimeIndex(pd.to_datetime(valid, utc=True))
    return np.isin(t.tz_convert(D.TZ).hour, D.NIGHT_LOCAL)


def hold(valid, p, fallback=None):
    """P(OD 25) with the night hours held (module docstring). valid: the forecast's valid times in lead order;
    p: P(OD 25) per lead; fallback: values for a night already running at the issue time (None or NaN: keep p).
    Returns (p_held, source) with source per lead: "" (not a night hour), "evening" (held from the last hour before
    the night), "state" (from fallback) or "kept" (night hour left as it was)."""
    p = np.asarray(p, dtype=float)
    out = p.copy()
    night = night_mask(valid)
    fb = None if fallback is None else np.asarray(fallback, dtype=float)
    src = np.full(len(p), "", dtype=object)
    anchor = None                                  # value of the last non-night hour seen
    for k in range(len(p)):
        if not night[k]:
            anchor = p[k]
            continue
        if anchor is not None and np.isfinite(anchor):
            out[k], src[k] = anchor, EVENING
        elif fb is not None and np.isfinite(fb[k]):
            out[k], src[k] = fb[k], STATE
        else:
            src[k] = KEPT
    return out, src


def apply(out, od_now):
    """The forecast frame of an entry with the hold applied: p_od25 held, the fields derived from it recomputed
    (od_pred, od_certainty, next change, P(change within 48 h), change window). Adds p_od25_unheld and night_hold.
    Returns (frame, next change, info)."""
    from fra import blend as BL
    out = out.copy()
    p0 = out["p_od25"].to_numpy(dtype=float)
    fb = out["p_od25_decision"].to_numpy(dtype=float) if "p_od25_decision" in out else None
    p, src = hold(out["valid_utc"], p0, fb)
    p = np.round(np.clip(p, 0.0, 1.0), 3)
    out["p_od25_unheld"] = p0
    out["p_od25"] = p
    out["night_hold"] = src
    out["od_pred"] = np.where(p >= 0.5, 25, 7)
    out["od_certainty"] = (np.abs(p - 0.5) * 2).round(3)
    change, cinfo = BL.next_change(out["valid_utc"], p, int(od_now), mode="hysteresis")
    out["next_change_utc"] = change
    out["p_change_48h"] = round(float(cinfo.get("p_change_48h", np.nan)), 3)
    out["change_window_start"], out["change_window_end"] = cinfo.get("window_start"), cinfo.get("window_end")
    info = dict(night_hours=int((src != "").sum()), from_evening=int((src == EVENING).sum()),
                from_state=int((src == STATE).sum()), kept=int((src == KEPT).sum()),
                changed=int((np.abs(p - np.round(p0, 3)) > 1e-9).sum()))
    return out, change, info


def forecast(issue=None, variant=None, models=None, n_paths=None):
    """Registry entry 'fra.nighthold:forecast': the forecast of fra.blendnow (the blend started from the direction
    flown in the issue hour; the official blend when that state is not available) with the night hours held.
    Same return value and columns as fra.blendnow.forecast() plus p_od25_unheld and night_hold; if the hold itself
    fails the forecast of fra.blendnow is returned unchanged (night_hold_ok False)."""
    from fra import blendnow as BN
    out, iss, od_now, change = BN.forecast(issue, variant=variant, models=models, n_paths=n_paths)
    attrs = dict(out.attrs.get("blend") or {})
    try:
        held, ch, info = apply(out, od_now)
        held["night_hold_ok"] = True
        attrs["night_hold"] = dict(ok=True, **info)
        held.attrs["blend"] = attrs
        return held, iss, od_now, ch
    except Exception as ex:   # never lose the hour
        out = out.copy()
        out["night_hold_ok"] = False
        attrs["night_hold"] = dict(ok=False, error=f"{type(ex).__name__}: {str(ex)[:160]}")
        out.attrs["blend"] = attrs
        return out, iss, od_now, change


if __name__ == "__main__":
    # python -m fra.nighthold [ISSUE_UTC]     forecast for the current (or a past) hour, writes nothing
    import sys
    a = sys.argv[1:]
    out, iss, od_now, change = forecast(a[0] if a else None)
    print(out.attrs.get("blend", {}).get("night_hold"), "| next change", change)
    cols = ["valid_utc", "lead_h", "p_od25", "p_od25_unheld", "night_hold", "od_pred"]
    print(out[cols].iloc[:30].to_string(index=False))
