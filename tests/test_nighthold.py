import numpy as np
import pandas as pd

from fra import nighthold as NH


def _valid(first_local, n=48):
    """n hourly valid times starting at a local (Europe/Berlin) wall-clock hour."""
    t0 = pd.Timestamp(first_local, tz="Europe/Berlin").tz_convert("UTC")
    return pd.date_range(t0, periods=n, freq="h")


def test_night_hours_take_the_last_evening_value():
    v = _valid("2026-11-20 15:00")                     # 15:00 local: the 22:00 hour is lead index 7
    p = np.linspace(0.1, 0.9, 48)
    out, src = NH.hold(v, p)
    hours = v.tz_convert("Europe/Berlin").hour
    night = np.isin(hours, (23, 0, 1, 2, 3, 4))
    assert (src[~night] == "").all() and np.array_equal(out[~night], p[~night])      # day hours untouched
    first = np.flatnonzero(night)[:6]
    assert hours[first[0] - 1] == 22 and np.allclose(out[first], p[first[0] - 1])    # first night: the 22:00 value
    second = np.flatnonzero(night)[6:12]
    assert np.allclose(out[second], p[second[0] - 1]) and (src[night] == NH.EVENING).all()


def test_a_running_night_takes_the_fallback_or_stays():
    v = _valid("2026-11-21 02:00")                     # issued inside the night: 02, 03, 04 have no evening hour
    p = np.full(48, 0.4)
    fb = np.full(48, 0.02)
    out, src = NH.hold(v, p, fb)
    assert list(src[:3]) == [NH.STATE] * 3 and np.allclose(out[:3], 0.02) and src[3] == ""
    out2, src2 = NH.hold(v, p)                         # no fallback: left as they are, flagged
    assert list(src2[:3]) == [NH.KEPT] * 3 and np.allclose(out2[:3], 0.4)
    out3, src3 = NH.hold(v, p, np.full(48, np.nan))    # a fallback that is not finite counts as none
    assert list(src3[:3]) == [NH.KEPT] * 3


def test_clock_change_nights_are_held_whole():
    v = _valid("2026-10-24 20:00")                     # the night of 25 Oct 2026 has seven hours (02:00 twice)
    p = np.arange(48, dtype=float) / 100
    out, src = NH.hold(v, p)
    hours = v.tz_convert("Europe/Berlin").hour
    first_night = [k for k in range(3, 11) if hours[k] in (23, 0, 1, 2, 3, 4)]
    assert len(first_night) == 7 and np.allclose(out[first_night], p[2]) and hours[2] == 22


def test_apply_recomputes_the_fields_that_follow_the_probability():
    v = _valid("2026-11-20 18:00")
    p = np.r_[np.full(4, 0.2), np.full(4, 0.7), np.full(40, 0.2)]      # 18-21 east, 22-01 west, then east
    frame = pd.DataFrame({"valid_utc": v, "lead_h": np.arange(1, 49), "p_od25": p, "p_od25_decision": p,
                          "p_rwy18_open": 0.99, "od_now": 7})
    out, change, info = NH.apply(frame, 7)
    hours = v.tz_convert("Europe/Berlin").hour
    night = np.isin(hours, (23, 0, 1, 2, 3, 4))
    first = np.flatnonzero(night)[:6]
    assert np.allclose(out["p_od25"].to_numpy()[first], 0.7)                         # the whole night follows 22:00
    assert ((out["p_od25"] >= 0.5) == (out["od_pred"] == 25)).all()
    assert np.allclose(out["od_certainty"], (np.abs(out["p_od25"] - 0.5) * 2).round(3))
    assert np.array_equal(out["p_od25_unheld"].to_numpy(), p) and info["from_evening"] == 12 and info["kept"] == 0
    assert (out["p_rwy18_open"] == 0.99).all()                                       # Runway 18 is not touched
