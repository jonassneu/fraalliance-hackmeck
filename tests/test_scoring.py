import pandas as pd

from fra.scoring import iso


def test_iso_handles_aware_naive_and_missing():
    t = pd.Timestamp("2026-11-28 15:00", tz="UTC")
    col = pd.Series([t])
    assert iso(t) == "2026-11-28T15:00:00+00:00"
    assert iso(col.values[0]) == "2026-11-28T15:00:00+00:00"  # .values drops the time zone
    assert iso(pd.Timestamp("2026-11-28 16:00", tz="Europe/Berlin")) == "2026-11-28T15:00:00+00:00"
    assert iso(None) is None and iso(pd.NaT) is None


def _rows():
    """Six scored rows of one forecast: the right calls sit in the busy hours, the wrong ones in quiet hours."""
    return pd.DataFrame(dict(
        lead_h=[1, 6, 24, 25, 40, 48],
        y=[25, 25, 7, 7, 25, 25],
        od_pred=[25, 25, 25, 7, 7, 25],
        rule_baseline_od=[25, 7, 7, 7, 25, 25],
        prog_od=[7, 25, 7, 25, 25, 25],
        od_now=[25, 25, 25, 25, 25, 25],
        p_od25=[0.9, 0.8, 0.7, 0.2, 0.4, 0.9],
        prog_real=[1.0, 1.0, 1.0, 1.0, 0.0, 1.0],
        moves=[60.0, 40.0, 0.0, 50.0, 2.0, 48.0]))


def test_flight_metrics_weights_each_hour_by_its_movements():
    from fra.scoring import FLIGHT_HORIZONS, flight_metrics
    f = flight_metrics(_rows())
    assert list(f) == list(FLIGHT_HORIZONS) == ["1-24", "25-48", "1-48"]
    near, far, both = f["1-24"], f["25-48"], f["1-48"]
    # next 24 h: the one wrong hour had no traffic, so every flight was right while only 2 of 3 hours were
    assert (near["n"], near["n_flights"], near["acc"], near["acc_hours"]) == (3, 100, 1.0, 0.6667)
    assert (near["rule"], near["prog"], near["pers"]) == (0.6, 0.4, 1.0)
    # 25-48 h: 50 + 48 of 100 flights right (the wrong hour carried 2 movements)
    assert (far["n"], far["n_flights"], far["acc"], far["acc_hours"]) == (3, 100, 0.98, 0.6667)
    assert (both["n"], both["n_flights"], both["acc"]) == (6, 200, 0.99)


def test_flight_metrics_without_traffic_or_rows():
    from fra.scoring import flight_metrics
    quiet = _rows().assign(moves=0.0)
    assert flight_metrics(quiet)["1-24"] == dict(n=3, n_flights=0)
    assert flight_metrics(_rows().iloc[:0])["1-48"] == dict(n=0, n_flights=0)


def test_od_metrics_keeps_the_hour_based_numbers_and_adds_flight_weights():
    from fra.scoring import od_metrics
    d = _rows()
    plain = od_metrics(d.drop(columns="moves"))
    with_flights = od_metrics(d)
    assert "acc_flights" not in plain
    assert {k: with_flights[k] for k in plain} == plain          # nothing that existed before changes
    assert plain["acc"] == 0.6667 and with_flights["acc_flights"] == 0.99
    assert (with_flights["rule_flights"], with_flights["prog_flights"], with_flights["pers_flights"]) == (0.8, 0.45, 0.75)
