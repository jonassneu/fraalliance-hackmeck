import pandas as pd

from fra.scoring import iso


def test_iso_handles_aware_naive_and_missing():
    t = pd.Timestamp("2026-11-28 15:00", tz="UTC")
    col = pd.Series([t])
    assert iso(t) == "2026-11-28T15:00:00+00:00"
    assert iso(col.values[0]) == "2026-11-28T15:00:00+00:00"  # .values drops the time zone
    assert iso(pd.Timestamp("2026-11-28 16:00", tz="Europe/Berlin")) == "2026-11-28T15:00:00+00:00"
    assert iso(None) is None and iso(pd.NaT) is None
