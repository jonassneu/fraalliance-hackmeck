import json
import re

from fra import simplepage as SP
from fra import siteui


def _payload(with_live=True):
    hours = [dict(t=f"2026-11-29T{h:02d}:00:00+00:00", p25=0.1 + 0.02 * h, p18=0.99, od=7, rule=7, wd=90, ws=5.0, wg=9.0, pg=0.0,
                  pgp=0.9) for h in range(3, 24)]
    od = {"1": dict(n=400, acc=0.96, acc_flights=0.975, prog_flights=0.93), "24": dict(n=400, acc=0.9, acc_flights=0.92, prog_flights=0.94)}
    live = dict(windows={"30d": dict(od=od, flights={"1-24": dict(n_flights=1000, acc=0.956, prog=0.937)})}) if with_live else {}
    return dict(issue="2026-11-29T02:00:00+00:00", generated="2026-11-29T02:30:44+00:00", od_now=7, hours=hours, live=live,
                since="2026-11-22T04:00:00+00:00", change=dict(t="2026-11-29T13:00:00+00:00", start="2026-11-29T11:00:00+00:00",
                                                               end="2026-11-29T14:00:00+00:00"),
                traffic=dict(perHour=[0] * 5 + [40, 70, 74] + [60] * 16, share18=0.6),
                geo=dict(runways=[dict(ref="18", a=[-3167, -3875], b=[-3194, 96])], area=[[0, 0], [10, 0], [10, 10]]),
                quality=dict(big="not needed on the start page"))


def _embedded(html):
    return json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', html, re.S).group(1))


def test_the_page_carries_only_what_it_shows():
    html = SP.page(_payload())
    d = _embedded(html)
    assert set(d) == {"issue", "generated", "od_now", "since", "change", "hours", "flights", "leads", "dep18", "geo", "record"}
    assert d["od_now"] == 7 and len(d["hours"]) == 21 and set(d["hours"][0]) == {"t", "p25", "p18", "wd", "ws", "pg"}
    assert d["flights"] == dict(acc=0.956, prog=0.937)
    assert d["leads"] == {"1": dict(acc=0.975, prog=0.93), "24": dict(acc=0.92, prog=0.94)}
    assert d["dep18"] == 22                        # 74 movements in the busiest hour, half take-offs, 6 of 10 on Runway 18
    assert "not needed" not in html and len(html) < 60_000


def _day(date, replay, w, r, p):
    return dict(date=date, replay=replay, g={k: [w, r, p] for k in ("1", "6", "24", "48", "1-24")})


def test_record_adds_days_up_into_windows():
    import datetime as dt
    end = dt.date(2026, 11, 30)
    days = [_day(str(end - dt.timedelta(days=k)), k >= 30, 100, 90 if k >= 30 else 95, 80) for k in range(199, -1, -1)]
    rec = SP.record(days)
    assert set(rec["windows"]) == {"30", "90", "180"}            # 200 days: no 365-day window
    w30, w180 = rec["windows"]["30"], rec["windows"]["180"]
    assert w30["replay"] is False and w30["g"]["1-24"] == dict(acc=0.95, prog=0.8)
    assert w180["replay"] is True and w180["g"]["24"]["acc"] == round((30 * 95 + 150 * 90) / 18000, 4)
    assert rec["live_from"] == "2026-11-01"
    assert SP.record([]) is None and SP.record(None) is None
    assert set(SP.record(days[-5:])["windows"]) == {"30"}       # a young installation shows what it has


def test_no_live_record_means_no_flights_line():
    d = _embedded(SP.page(_payload(with_live=False)))
    assert d["flights"] is None and d["leads"] is None


def _links(html):
    return re.search(r'<nav class="links" aria-label="More">(.*?)</nav>', html, re.S).group(1)


def test_the_site_is_one_page_unless_an_operator_adds_more():
    html = SP.page(_payload())
    assert siteui.PAGES == [] and _links(html) == ""          # no charts page, no 3D view: nothing to link to
    assert "charts.html" not in html and "airport3d.html" not in html
    more = SP.page(_payload(), pages=[("lab", "lab.html", "Model lab")])
    assert _links(more) == '<a href="lab.html">Model lab</a>'


def test_the_page_has_its_controls():
    html = SP.page(_payload())
    for control in ('id="theme"', 'id="full"', 'data-n="12"', 'data-n="24"', 'data-n="48"', 'data-z="UTC"'):
        assert control in html
    assert "__" not in re.sub(r"<script.*?</script>", "", html, flags=re.S)       # every placeholder was filled
    dark = re.findall(r"--bg:#000;[^}]*", html)
    assert len(dark) == 2 and dark[0] == dark[1]              # the system's dark and the chosen dark are the same colours


def test_a_closing_script_tag_in_the_data_cannot_end_the_block():
    p = _payload()
    p["issue"] = "</script><b>x"
    html = SP.page(p)
    assert "</script><b>x" not in html and _embedded(html)["issue"] == "</script><b>x"   # escaped in the page, intact once parsed
