import numpy as np
import pandas as pd

from fra import predict as FP
from fra import singleruns

H = pd.Timedelta(hours=1)


def test_a_run_stays_live_when_the_clock_passes_the_full_hour():
    issue = pd.Timestamp("2026-11-29 03:00", tz="UTC")
    assert not FP.is_past(issue, issue + 0.5 * H)                    # the hourly job, on time
    assert not FP.is_past(issue, issue + H + pd.Timedelta("5s"))     # started 03:59, held up by timeouts
    assert not FP.is_past(issue, issue + 2 * H)
    assert FP.is_past(issue, issue + 2 * H + pd.Timedelta("1s"))     # a past hour: forecast from the archives
    assert FP.is_past(pd.Timestamp("2026-10-15 12:00", tz="UTC"))


def _stitched(now):
    """What singleruns.live_run() returns at `now`: yesterday 00:00 to four days ahead, labelled by the clock."""
    init = now.floor("6h") - 6 * H
    valid = pd.date_range(now.floor("D") - 24 * H, periods=5 * 24, freq="h")
    d = pd.DataFrame({"init": init, "valid": valid, "lead_h": ((valid - init) / H).astype(int)})
    for c in {**singleruns.NAMES, **singleruns.UPPER_NAMES}.values():
        d[c] = 200.0 if "direction" in c else 8.0
    return d


def test_the_stitched_forecast_serves_the_issue_hour_across_a_cycle():
    issue = pd.Timestamp("2026-11-29 05:00", tz="UTC")
    leads = list(range(1, 49))
    for now in (issue + 0.5 * H, issue + H + pd.Timedelta("5s")):    # 05:30, and 06:00:05 with the 06 UTC cycle begun
        raw = _stitched(now)
        runs = FP.stitched_run(issue, raw)
        assert (runs["init"] == pd.Timestamp("2026-11-28 18:00", tz="UTC")).all()
        assert (runs["lead_h"] == ((runs["valid"] - runs["init"]) / H).astype(int)).all()
        f = singleruns._features(runs, pd.DatetimeIndex([issue]), leads)
        assert len(f) == 48 and f[["wind_speed", "tw25", "tw25_roll6", "tw25_100m"]].notna().all().all()
    f = singleruns._features(raw, pd.DatetimeIndex([issue]), leads)  # the clock's label alone: no run for this issue
    assert f["wind_speed"].isna().all()


def test_on_time_the_stitched_label_is_the_clocks_label():
    for hour in range(24):
        issue = pd.Timestamp("2026-11-29", tz="UTC") + hour * H
        raw = _stitched(issue + 0.5 * H)
        assert (FP.stitched_run(issue, raw)["init"] == raw["init"]).all()
        assert np.array_equal(FP.stitched_run(issue, raw)["lead_h"], raw["lead_h"])
