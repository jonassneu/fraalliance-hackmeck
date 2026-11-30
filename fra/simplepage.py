"""The page: which way Frankfurt flies, when that changes, and the next 48 hours, for anyone on any screen.

    site/index.html   written by fra.dashboard.render()

One column on a phone, two on a wide screen (the answer on the left, the hours next to it, nothing important below
the first screen). System type, few words. The answers come in the order people ask them:

    which way planes fly now (and since when, and the wind),
    when that changes and how sure it is,
    the next 48 hours hour by hour: our direction, how sure it is, the official forecast, the wind along the
        runways and Runway 18 West on one time axis,
    Runway 18 West, where landings come in from (a small map with the towns under the approach),
    and how often the forecast was right, next to the official one, over the last 30, 90, 180 or 365 days.

The hours: a ruler under the lanes has a tick for every hour and names as many times as fit (the weekday at midnight);
those hours run up through the lanes as hairlines. A finger or the pointer on the lanes reads one hour: a line where
it starts, the hour shaded, its time on the ruler, its values next to each lane's name; letting go springs back to
now. 12 / 24 / 48 h zooms. The button next to it puts the hours on the whole screen: upright the lanes grow, lying
down (and on a desk) the names move to the left of the lanes; a phone is turned on its side where the browser allows.
A new forecast is then drawn in place, so a wall display can stay in full screen.

Colour carries the direction everywhere: blue is east, green is west; pale means less sure. How sure is a curve
in the direction's colour: the higher, the surer; at the bottom it could go either way, which is where a change happens. Chances are
written as a word and a number and never as 0 % or 100 %; the low grey blocks with
the moon are the night without flights. Light or dark follows the system until the reader presses the button in the
top corner. The page is built from fra.dashboard.payload and reads the clock in the browser, so "today", "tomorrow"
and the night are right whenever it is opened; it reloads itself when the next forecast is due. A change that falls
into the night (local 23, 0-4) is shown at 05:00, where it is flown.
"""

import json
from datetime import date, timedelta

from fra import siteui

TITLE = "Frankfurt Airport · which way planes fly"
DARK = ("--bg:#000;--ink:#f5f5f7;--ink2:#a1a1a6;--hair:rgba(255,255,255,.18);--fill:#1c1c1e;--east:#9fb3f5;--west:#4fc7ae;"
        "--night:#2c2c2e;--mute:#3a3a3c;--ok:#30d158;--warn:#ff9f0a;--bad:#ff6961;--water:#28415c")


def data(d):
    """The values the page shows, from a fra.dashboard.payload()."""
    w = ((d.get("live") or {}).get("windows") or {}).get("30d") or {}
    fl = w.get("flights") or {}

    def group(key):
        g = fl.get(key) or {}
        return dict(acc=g.get("acc"), prog=g.get("prog")) if g.get("n_flights") and g.get("acc") is not None else None

    leads = {}
    for lead in ("1", "6", "24", "48"):
        o = (w.get("od") or {}).get(lead) or {}
        if o.get("n") and o.get("acc_flights") is not None:
            leads[lead] = dict(acc=o["acc_flights"], prog=o.get("prog_flights"))
    tr = d.get("traffic") or {}
    per = [x for x in (tr.get("perHour") or []) if x]
    dep18 = round(max(per) / 2 * tr.get("share18", 0)) if per and tr.get("share18") else None
    keys = ("t", "p25", "p18", "wd", "ws", "pg")
    return dict(issue=d.get("issue"), generated=d.get("generated"), od_now=d.get("od_now"), since=d.get("since"),
                change=d.get("change"), hours=[{k: h.get(k) for k in keys} for h in d.get("hours") or []],
                flights=group("1-24"), leads=leads or None, dep18=dep18, geo=d.get("geo"),
                record=record((d.get("live") or {}).get("ledger")))


WINDOWS = (30, 90, 180, 365)


def record(days):
    """How often it was right over the last 30 / 90 / 180 / 365 days, from fra.dashboard's day ledger: per window the
    share of flights right, ours and the official forecast's, per group of hours ahead, and whether replayed days
    (before the live record) are in it. A window longer than the ledger is left out; None without a ledger."""
    if not days:
        return None
    end, first = date.fromisoformat(days[-1]["date"]), days[0]["date"]
    out = {}
    for n in WINDOWS:
        start = (end - timedelta(days=n - 1)).isoformat()
        if start < first and n != WINDOWS[0]:
            break
        sel = [x for x in days if x["date"] >= start]
        g = {}
        for k in ("1", "6", "24", "48", "1-24"):
            w, r, p = (sum(x["g"][k][i] for x in sel if k in x["g"]) for i in range(3))
            if w:
                g[k] = dict(acc=round(r / w, 4), prog=round(p / w, 4))
        if "1-24" in g:
            out[str(n)] = dict(g=g, replay=any(x.get("replay") for x in sel))
    live = [x["date"] for x in days if not x.get("replay")]
    return dict(windows=out, live_from=live[0] if live else None) if out else None


def page(d, pages=None):
    """The page's HTML for a fra.dashboard.payload(). pages: [(key, href, title)] of further pages to link at the foot
    (default fra.siteui.PAGES, which is empty)."""
    links = "".join(f'<a href="{h}">{t}</a>' for _, h, t in (siteui.PAGES if pages is None else pages))
    return (PAGE.replace("__TITLE__", TITLE).replace("__META__", siteui.meta(TITLE)).replace("__LOGO__", siteui.LOGO)
            .replace("__LINKS__", links).replace("__DARK__", DARK)
            .replace("__DATA__", json.dumps(data(d), separators=(",", ":")).replace("</", "<\\/")))


PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>__TITLE__</title>
__META__
<meta name="theme-color" content="#ffffff" media="(prefers-color-scheme:light)">
<meta name="theme-color" content="#000000" media="(prefers-color-scheme:dark)">
<script>try{var t=localStorage.getItem('fra-theme');if(t==='dark'||t==='light')document.documentElement.dataset.theme=t}catch(e){}</script>
<style>
:root{color-scheme:light dark;--bg:#fff;--ink:#1d1d1f;--ink2:#6e6e73;--hair:rgba(0,0,0,.12);--fill:#f2f2f4;--east:#2c3e66;--west:#1f9e89;
  --night:#e8e8ed;--mute:#dedee3;--ok:#248a3d;--warn:#b25000;--bad:#c9302c;--water:#bcd6ee;
  --font:-apple-system,BlinkMacSystemFont,"SF Pro Display","SF Pro Text","Segoe UI",Roboto,system-ui,sans-serif;
  --ease:cubic-bezier(.2,.8,.2,1)}
/* dark: what the system asks for, unless the reader chose with the button in the top corner */
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){__DARK__}}
:root[data-theme=dark]{color-scheme:dark;__DARK__}
:root[data-theme=light]{color-scheme:light}
*{box-sizing:border-box}
html{font-size:100%;-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--ink);font:400 1.0625rem/1.47 var(--font);-webkit-font-smoothing:antialiased;
  font-variant-numeric:tabular-nums;-webkit-tap-highlight-color:transparent}
main{max-width:44rem;margin:0 auto;padding:max(1.25rem,env(safe-area-inset-top)) max(1.5rem,env(safe-area-inset-right)) 3rem max(1.5rem,env(safe-area-inset-left))}
p,h1,dl,dd{margin:0}
a{color:inherit}
button{font:inherit;color:inherit;border:0;background:none;padding:0;cursor:pointer}

.top{display:flex;align-items:center;gap:.5rem;min-height:2.75rem;font-size:.9375rem;font-weight:600;letter-spacing:-.005em}
.top>svg{width:1.375rem;height:1.375rem;flex:none}
/* round icon buttons: a 44 px target, the icon itself on the edge of the column */
.ib{flex:none;display:grid;place-items:center;width:2.75rem;height:2.75rem;margin-right:-.75rem;border-radius:50%;color:var(--ink2);transition:transform .1s ease-out}
.ib svg{width:1.25rem;height:1.25rem}
.ib:active{transform:scale(.9)}
@media (hover:hover){.ib:hover{background:var(--fill);color:var(--ink)}}
.top .ib{margin-left:auto}

section{margin-top:3.5rem}
.now{margin-top:2.75rem}
.k{font-size:.9375rem;font-weight:600;color:var(--ink2)}
/* tracking and leading follow the size: the largest type is the tightest */
.dir{display:flex;align-items:center;gap:.14em;margin-top:.1em;font-size:clamp(4.5rem,24vw,8.75rem);font-weight:700;
  line-height:.98;letter-spacing:-.045em;color:var(--dc)}
.dir svg{width:.74em;height:.74em;flex:none;stroke-width:2.6}
.big{margin-top:.15em;font-size:clamp(2.25rem,10.5vw,3.5rem);font-weight:700;line-height:1.05;letter-spacing:-.03em}
.sub{margin-top:.5rem;color:var(--ink2)}
.sub+.sub{margin-top:.125rem}
.sub:empty{display:none}
.sub b{font-weight:600;color:var(--dc,var(--ink))}
[data-d="25"]{--dc:var(--west)}
[data-d="7"]{--dc:var(--east)}

/* the picture under the answer: west on the left, east on the right, the plane heads where planes fly */
.track{display:flex;align-items:center;gap:.75rem;margin-top:1.5rem;font-size:.8125rem;font-weight:600}
.track span{flex:none;opacity:.42}
.track small{font-size:inherit;font-weight:400;margin:0 .35em;color:var(--ink2)}
.track .w{color:var(--west)}
.track .e{color:var(--east)}
.track[data-d="25"] .w,.track[data-d="7"] .e{opacity:1}
.rail{position:relative;flex:1;height:1.75rem}
.rail::before{content:"";position:absolute;left:0;right:0;top:50%;height:2px;margin-top:-1px;border-radius:1px;background:var(--hair)}
.plane{position:absolute;top:0;left:0;width:1.75rem;height:1.75rem;margin-left:-.875rem;fill:var(--dc);
  transform:translateX(var(--x0));transition:transform 1.1s var(--ease)}
.rail.go .plane{transform:translateX(var(--x1))}
.track[data-d="25"] .plane svg{transform:scaleX(-1)}
.plane svg{display:block;width:100%;height:100%}
.facts{display:flex;gap:2.5rem;margin-top:1.75rem}
.facts dt{font-size:.8125rem;font-weight:600;color:var(--ink2)}
.facts dd{font-weight:600}

/* the next 48 hours: every lane shares one time axis and one cursor */
.row{display:flex;align-items:center;justify-content:space-between;gap:1rem}
.tools{display:flex;align-items:center;gap:.25rem}
.pick{display:inline-flex;padding:2px;border-radius:.5rem;background:var(--fill);font-size:.8125rem;font-weight:600}
.pick button{min-width:2.75rem;height:1.75rem;padding:0 .625rem;border-radius:.375rem;color:var(--ink2);transition:transform .1s ease-out}
.pick button:active{transform:scale(.96)}
.pick button[aria-pressed=true]{background:var(--bg);color:var(--ink);box-shadow:0 1px 2px rgba(0,0,0,.14)}
.when{margin-top:1rem;font-weight:600}
.lanes{position:relative;margin-top:.25rem;touch-action:pan-y;cursor:crosshair;-webkit-user-select:none;user-select:none}
.cap{position:relative;z-index:1;display:flex;justify-content:space-between;align-items:baseline;gap:1rem;padding-top:.875rem;background:var(--bg);font-size:.8125rem;font-weight:600;color:var(--ink2)}
.cap b{font-weight:600;color:var(--ink);white-space:nowrap}
.lane{position:relative;display:block;width:100%;margin-top:.25rem}
.band{height:3.25rem;margin-top:1.3rem}
.thin{height:.625rem}
.plot{height:2.75rem;overflow:visible}
.seg{position:absolute;top:0;bottom:0;border-radius:.625rem;background:var(--dc)}
.thin .seg{border-radius:.3125rem}
.seg.n{top:32%;bottom:32%;display:flex;align-items:center;justify-content:center;background:var(--night)}
.seg.n svg{width:.75rem;height:.75rem;fill:var(--ink2);opacity:.75}
.thin .seg.n{top:25%;bottom:25%}
.seg.q{background:var(--mute)}
.seg.ok{background:color-mix(in srgb,var(--ok) 70%,var(--bg))}
.seg.wa{background:var(--warn)}
.seg.no{background:var(--bad)}
.marks{position:absolute;z-index:1;left:0;right:0;top:-1.1rem;height:1rem;font-size:.75rem;font-weight:600;color:var(--ink2);pointer-events:none}
.marks i{padding:0 .25rem;background:var(--bg)}
.marks i,.axis i{position:absolute;top:0;font-style:normal;white-space:nowrap;transform:translateX(-50%)}
/* the ruler under the lanes: a tick for every hour, a longer one with the time where there is room, the weekday at midnight;
   the labelled hours run up through the lanes as hairlines */
.grid{position:absolute;top:1.6rem;bottom:0;pointer-events:none}
.grid i{position:absolute;top:0;bottom:0;width:1px;margin-left:-.5px;background:var(--hair)}
.grid i.d{background:var(--ink2);opacity:.5}
.axis{position:relative;height:1.75rem;font-size:.75rem;font-weight:500;color:var(--ink2)}
.axis s{position:absolute;top:0;width:1px;height:.25rem;margin-left:-.5px;background:var(--ink2);opacity:.4}
.axis s.m{height:.5rem;opacity:.8}
.axis i{top:.625rem}
.axis i.l{transform:none}
.axis i.d{font-weight:700;color:var(--ink)}
/* the picked hour: a line where it starts, the hour itself shaded, its time on the ruler */
.cur{position:absolute;top:1.6rem;bottom:-.5rem;left:0;width:2px;margin-left:-1px;border-radius:1px;background:var(--ink);opacity:0;pointer-events:none;transition:opacity .25s ease}
.cur::after{content:"";position:absolute;top:0;bottom:.5rem;left:2px;width:var(--hw,0);background:var(--ink);opacity:.1}
.cur.on{opacity:1;transition:none}
.tip{position:absolute;top:.5rem;z-index:1;transform:translateX(-50%);padding:.0625rem .4375rem;border-radius:.4375rem;background:var(--ink);color:var(--bg);
  font-weight:600;white-space:nowrap;opacity:0;pointer-events:none;transition:opacity .25s ease}
.tip.on{opacity:1;transition:none}
.plot .zero{stroke:var(--hair);stroke-width:1;vector-effect:non-scaling-stroke}
.plot svg{display:block;width:100%;height:100%;overflow:visible}
.plot .line{fill:none;stroke:var(--dc);stroke-width:2;vector-effect:non-scaling-stroke;stroke-linejoin:round}
.plot .area{fill:var(--dc);opacity:.2}
.cap b small{font-size:inherit;font-weight:500;color:var(--ink2)}

.state{display:flex;align-items:center;gap:.3em}
.state svg{width:.8em;height:.8em;flex:none;stroke:var(--ok)}
.state.warn{color:var(--warn)}

/* where landings come in from */
.map{position:relative;margin-top:.75rem;border-radius:.875rem;background:var(--fill);overflow:hidden}
.map svg{display:block;width:100%;height:auto}
.map i{position:absolute;font-style:normal;font-size:.75rem;font-weight:600;line-height:1;white-space:nowrap;color:var(--ink2);text-shadow:0 0 .2rem var(--fill),0 0 .2rem var(--fill),0 0 .2rem var(--fill),0 0 .2rem var(--fill)}
.map i.s{transform:translate(-50%,.5rem)}
.map i.n{transform:translate(-50%,-1.25rem)}
.map i.e{transform:translate(.55rem,-50%)}
.map i.w{transform:translate(calc(-100% - .55rem),-50%)}
.map i.on{color:var(--ink)}
.map .land{fill:var(--night)}
.map .water{fill:none;stroke:var(--water);stroke-width:26;stroke-linecap:round;stroke-linejoin:round}
.map .rw{stroke:var(--ink);stroke-width:16;stroke-linecap:round}
.map .app{fill:none;stroke:var(--dc);stroke-width:13;stroke-dasharray:70 46;stroke-linecap:round}
.map .dep{fill:none;stroke:var(--dc);stroke-width:13;stroke-linecap:round;opacity:.55}
.map .head{fill:var(--dc)}
.map .town{fill:var(--bg);stroke:var(--ink2);stroke-width:9}
.map .town.on{stroke:var(--ink)}

#gpick{margin-top:1.5rem}
#gpick[hidden]{display:none}
table{width:100%;margin-top:.75rem;border-collapse:collapse;font-size:.9375rem}
th,td{padding:.5rem 0;text-align:right;font-weight:400;border-top:1px solid var(--hair)}
th{font-size:.8125rem;font-weight:600;color:var(--ink2);border-top:0}
th:first-child,td:first-child{text-align:left}
td{color:var(--ink2)}
td:first-child,td.win{color:var(--ink)}
td.win{font-weight:600}

footer{margin-top:4rem;padding-top:1.5rem;border-top:1px solid var(--hair);color:var(--ink2);font-size:.9375rem}
.foot{display:flex;align-items:center;justify-content:space-between;gap:1rem;flex-wrap:wrap}
.links{display:flex;flex-wrap:wrap;gap:.5rem 1.75rem;margin-top:1.25rem;font-weight:600;color:var(--ink)}
.links a{text-decoration:none;padding:.375rem 0;transition:opacity .1s ease-out}
.links a::after{content:" \203A";color:var(--ink2)}
.links a:active{opacity:.5}
a:focus-visible,button:focus-visible,.lanes:focus-visible{outline:2px solid var(--ink);outline-offset:3px;border-radius:.375rem}
.fine{margin-top:1.25rem;font-size:.8125rem}
.old{color:var(--warn)}
#good-n{color:var(--ink2)}
@media (min-width:48rem){main{padding-top:3rem}section{margin-top:4.5rem}.now{margin-top:4rem}.band{height:4rem}.plot{height:3.5rem}}
/* wide screens: the answer on the left, the hours next to it, so nothing important needs scrolling */
@media (min-width:70rem){main{max-width:78rem;display:grid;grid-template-columns:minmax(0,5fr) minmax(0,6fr);column-gap:6rem;align-items:start;padding-left:3rem;padding-right:3rem}
  .top,footer{grid-column:1/-1}#now{grid-area:2/1}#next{grid-area:3/1}#tl{grid-area:2/2/span 2;margin-top:3.6875rem}
  #r18{grid-area:4/1}#good{grid-area:5/1}#paths{grid-area:4/2/span 2}
  .dir{font-size:clamp(6rem,9.5vw,8.75rem)}.big{font-size:clamp(2.5rem,4.4vw,3.5rem)}}
/* full screen: the hours take the whole display. Upright the lanes stay stacked and grow; lying down (and on a desk)
   each lane's name and value move to its left and the hours get the full width */
html.lock{overflow:hidden}
#tl.full{position:fixed;inset:0;z-index:20;margin:0;display:grid;grid-template-columns:auto minmax(0,1fr) auto;grid-template-rows:auto auto minmax(13rem,46rem) auto;
  align-content:center;column-gap:1rem;overflow:auto;background:var(--bg);
  padding:max(.75rem,env(safe-area-inset-top)) max(1.5rem,env(safe-area-inset-right)) max(.75rem,env(safe-area-inset-bottom)) max(1.5rem,env(safe-area-inset-left))}
#tl.full .row{display:contents}
#tl.full .k{grid-area:1/1;align-self:center}
#tl.full .tools{grid-area:1/3}
#tl.full .when{grid-area:2/1/auto/span 3;margin-top:.25rem}
#tl.full .lanes{grid-area:3/1/auto/span 3;display:grid;grid-template-rows:auto 1.2fr auto 1.5fr auto auto auto 1.5fr auto auto;touch-action:none}
#tl.full .axis{grid-area:4/1/auto/span 3}
#tl.full .band{height:auto;min-height:3.25rem}
#tl.full .plot{height:100%;min-height:2.75rem}
@media (min-aspect-ratio:1/1){
  #tl.full{grid-template-rows:auto minmax(13rem,46rem) auto}
  #tl.full .when{grid-area:1/2;margin:0;align-self:center}
  #tl.full .lanes{grid-area:2/1/auto/span 3;grid-template-columns:minmax(9rem,13rem) minmax(0,1fr);grid-template-rows:1.2fr 1.5fr 2.5rem 1.5fr 2.5rem;gap:.375rem 1rem;padding-top:1.4rem}
  #tl.full .axis{grid-area:3/1/auto/span 3}
  #tl.full .cap{flex-direction:column;align-items:flex-start;justify-content:center;gap:0;padding:0;background:none;line-height:1.25}
  #tl.full .cap b{white-space:normal}
  #tl.full .lane{margin-top:0}
  #tl.full .band,#tl.full .plot{min-height:0}
  #tl.full .thin{align-self:center}
  #tl.full .grid,#tl.full .cur{top:1.4rem}
}
@media (min-width:64rem) and (min-height:40rem){#tl.full{padding-left:3rem;padding-right:3rem}#tl.full .cap,#tl.full .axis{font-size:.9375rem}#tl.full .k,#tl.full .when{font-size:1.125rem}
  #tl.full .lanes{grid-template-columns:minmax(11rem,15rem) minmax(0,1fr)}#tl.full .axis{height:2rem}}
.links:empty{display:none}
@media (prefers-reduced-motion:reduce){.plane{transition:none}}
@media (prefers-contrast:more){:root{--ink2:var(--ink);--hair:var(--ink)}}
</style>
</head>
<body>
<main>
  <div class="top">__LOGO__<span>Frankfurt Airport</span><button class="ib" id="theme"></button></div>

  <section class="now" id="now">
    <p class="k" id="now-k">Planes are flying</p>
    <h1 class="dir" id="dir"></h1>
    <div class="track" id="track" aria-hidden="true"><span class="w">West<small>25</small></span><div class="rail" id="rail"><div class="plane"><svg viewBox="0 0 32 32"><path d="M29 16c0 1.1-1.9 2-4.2 2H20l-6.6 9.5h-2.6l3-9.5H8.6L6 21.5H4L5.2 16 4 10.5h2L8.6 14h5.2l-3-9.5h2.6L20 14h4.8c2.3 0 4.2.9 4.2 2z"/></svg></div></div><span class="e"><small>07</small>East</span></div>
    <dl class="facts"><div id="f-since"><dt>Since</dt><dd></dd></div><div id="f-wind"><dt>Wind now</dt><dd></dd></div></dl>
  </section>

  <section id="next">
    <p class="k">Next change</p>
    <p class="big" id="next-t"></p>
    <p class="sub" id="next-s"></p>
    <p class="sub" id="next-w"></p>
  </section>

  <section id="tl">
    <div class="row"><p class="k" id="tl-k">Next 48 hours</p><div class="tools"><div class="pick" id="pick" role="group" aria-label="Hours shown"><button data-n="12">12 h</button><button data-n="24">24 h</button><button data-n="48" aria-pressed="true">48 h</button></div><button class="ib" id="full"></button></div></div>
    <p class="when" id="when">Now</p>
    <div class="lanes" id="lanes" role="img" tabindex="0">
      <div class="grid" id="grid" aria-hidden="true"></div>
      <div class="cap"><span>Direction</span><b id="v-d"></b></div>
      <div class="lane band" id="l-d"><div class="marks" id="marks" aria-hidden="true"></div></div>
      <div class="cap"><span>How sure</span><b id="v-p"></b></div>
      <div class="lane plot" id="l-p" aria-hidden="true"><svg id="l-ps" preserveAspectRatio="none"></svg></div>
      <div class="cap"><span>Official forecast</span><b id="v-o"></b></div>
      <div class="lane thin" id="l-o"></div>
      <div class="cap"><span>Wind along the runways</span><b id="v-w"></b></div>
      <svg class="lane plot" id="l-w" preserveAspectRatio="none" aria-hidden="true"></svg>
      <div class="cap"><span>Runway 18 West</span><b id="v-r"></b></div>
      <div class="lane thin" id="l-r"></div>
      <div class="cur" id="cur"></div>
    </div>
    <div class="axis" id="axis" aria-hidden="true"></div>
  </section>

  <section id="r18">
    <p class="k">Runway 18 West</p>
    <p class="big state" id="r18-t"></p>
    <p class="sub" id="r18-s"></p>
    <p class="sub" id="r18-n"></p>
  </section>

  <section id="paths">
    <p class="k">Where landings come from</p>
    <div class="map" id="map"></div>
    <p class="sub" id="map-s"></p>
    <p class="sub" id="map-n"></p>
  </section>

  <section id="good">
    <p class="k">How often it is right</p>
    <p class="big" id="good-t"></p>
    <p class="sub" id="good-s"></p>
    <div class="pick" id="gpick" role="group" aria-label="Days counted"></div>
    <table id="good-tab"></table>
    <p class="fine" id="good-n"></p>
  </section>

  <footer>
    <div class="foot"><p id="upd"></p><div class="pick" id="tz" role="group" aria-label="Time zone"><button data-z="Europe/Berlin" aria-pressed="true">Frankfurt</button><button data-z="UTC">UTC</button></div></div>
    <nav class="links" aria-label="More">__LINKS__</nav>
    <p class="fine">Wind forecasts: ECMWF and DWD via Open-Meteo. Flown direction and official forecast: Umwelthaus. Map: © OpenStreetMap contributors.</p>
  </footer>
</main>
<script type="application/json" id="data">__DATA__</script>
<script>
(() => {
  const D = JSON.parse(document.getElementById('data').textContent), HOUR = 36e5, LOCAL = 'Europe/Berlin';
  const $ = id => document.getElementById(id), ok = v => v !== null && v !== undefined;
  const hoursOf = d => (d.hours || []).map(h => ({ t: Date.parse(h.t), p: h.p25, r: h.p18, wd: h.wd, ws: h.ws, o: h.pg }));
  let ALL = hoursOf(D), H = ALL, span = 48, tz = LOCAL, sel = -1, off = 0, held = false;
  // the clock people read: Frankfurt time or UTC; the night without flights is always Frankfurt's
  const F = {}, f = (k, zone, o) => F[k + zone] || (F[k + zone] = new Intl.DateTimeFormat('en-GB', Object.assign({ timeZone: zone }, o)));
  const hourIn = (t, zone) => +f('h', zone, { hour: '2-digit', hourCycle: 'h23' }).format(t) % 24;
  const hm = t => f('hm', tz, { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(t);
  const wday = t => f('wd', tz, { weekday: 'short' }).format(t), wdayL = t => f('wl', tz, { weekday: 'long' }).format(t);
  const dmon = t => f('dm', tz, { weekday: 'short', day: 'numeric', month: 'short' }).format(t);
  const dayNo = t => { const p = Object.fromEntries(f('ymd', tz, { year: 'numeric', month: '2-digit', day: '2-digit' }).formatToParts(t).map(x => [x.type, +x.value])); return Date.UTC(p.year, p.month - 1, p.day) / 864e5; };
  const rel = (t, now) => { const n = dayNo(t) - dayNo(now); return n === 0 ? 'Today' : n === 1 ? 'Tomorrow' : wdayL(t); };
  const night = t => { const h = hourIn(t, LOCAL); return h >= 23 || h < 5; };   // no flights: the direction cannot change
  const dir = h => h.p >= 0.5 ? 25 : 7, NAME = { 25: 'West', 7: 'East' }, col = d => `var(--${d === 25 ? 'west' : 'east'})`;
  // a chance is never written as 0 % or 100 %: no forecast is certain
  const pct = v => Math.min(Math.max(Math.round(v * 100), 1), 99) + ' %', sure = h => Math.max(h.p, 1 - h.p);
  const likely = v => v >= 0.9 ? 'very likely' : v >= 0.7 ? 'likely' : v >= 0.57 ? 'probably' : 'open';
  const sureTxt = v => `${likely(v)} <small>${pct(v)}</small>`;
  const FROM = ['north', 'north-east', 'east', 'south-east', 'south', 'south-west', 'west', 'north-west'];
  const wind = h => ok(h.ws) && ok(h.wd) ? (h.ws < 1.5 ? 'calm' : `from the ${FROM[Math.round(h.wd / 45) % 8]} · ${Math.round(h.ws)} kt`) : '';
  const east = h => ok(h.ws) && ok(h.wd) ? h.ws * Math.cos((h.wd - 70) * Math.PI / 180) : null;   // wind from the east along the runways, kt
  const ARROW = { 7: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 12h18M13.5 4.5 21 12l-7.5 7.5"/></svg>',
                  25: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12H3M10.5 4.5 3 12l7.5 7.5"/></svg>' };
  const CHECK = '<svg viewBox="0 0 24 24" fill="none" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4.5 12.5 9.5 17.5 19.5 7"/></svg>';
  const MOON = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>';
  const ICON = { sun: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"/></svg>',
    moon: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" aria-hidden="true"><path d="M20.5 13.2A8.5 8.5 0 1 1 10.8 3.5a6.6 6.6 0 0 0 9.7 9.7z"/></svg>',
    grow: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 4h6v6M10 20H4v-6M20 4l-6.5 6.5M4 20l6.5-6.5"/></svg>',
    shrink: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 10h-6V4M4 14h6v6M14 10l6.5-6.5M10 14l-6.5 6.5"/></svg>' };
  let d0 = 7;   // the direction flown now

  function answers(now) {
    const fly = ALL.filter(h => !night(h.t) && h.t + HOUR > now), sleeping = night(now);
    // during the night the direction the first flights of the morning will fly
    d0 = sleeping && fly.length ? dir(fly[0]) : (D.od_now === 25 || D.od_now === 7 ? D.od_now : fly.length ? dir(fly[0]) : 25);
    $('now').dataset.d = d0; $('track').dataset.d = d0;
    $('now-k').textContent = sleeping ? `Night. From ${fly.length ? hm(fly[0].t) : '05:00'} planes fly` : 'Planes are flying';
    $('dir').innerHTML = d0 === 25 ? ARROW[25] + '<span>West</span>' : '<span>East</span>' + ARROW[7];
    const rail = $('rail'), w = rail.clientWidth;
    rail.style.setProperty('--x0', (d0 === 25 ? 0.78 : 0.22) * w + 'px'); rail.style.setProperty('--x1', (d0 === 25 ? 0.22 : 0.78) * w + 'px');
    requestAnimationFrame(() => requestAnimationFrame(() => rail.classList.add('go')));
    const since = D.since && D.od_now === d0 ? Date.parse(D.since) : NaN, days = Math.round((now - since) / 864e5);
    $('f-since').hidden = !(since > 0);
    if (since > 0) $('f-since').lastChild.textContent = dmon(since) + (days >= 2 ? ` · ${days} days` : `, ${hm(since)}`);
    const h0 = ALL.find(h => h.t + HOUR > now) || ALL[0], wn = h0 ? wind(h0) : '';
    $('f-wind').hidden = !wn; $('f-wind').lastChild.textContent = wn.replace('from the ', '').replace(/^./, c => c.toUpperCase());

    // next change: the first hour with flights whose direction differs
    const i = fly.findIndex(h => dir(h) !== d0), nx = $('next');
    if (i < 0) {
      nx.removeAttribute('data-d');
      $('next-t').textContent = 'None';
      const peak = fly.reduce((m, h) => Math.max(m, d0 === 25 ? 1 - h.p : h.p), 0);
      $('next-s').textContent = `${NAME[d0]} for the next 48 hours`; $('next-w').textContent = peak >= 0.2 ? `${pct(peak)} chance of ${NAME[d0 === 25 ? 7 : 25]} at the most` : '';
    } else {
      const c = fly[i], to = dir(c); let best = 0;
      for (let j = i; j < fly.length && dir(fly[j]) === to; j++) best = Math.max(best, to === 25 ? fly[j].p : 1 - fly[j].p);
      nx.dataset.d = to;
      $('next-t').textContent = c.t <= now + HOUR / 2 ? 'Now' : `${rel(c.t, now)} ${hm(c.t)}`;
      $('next-s').innerHTML = `to <b>${NAME[to]}</b> · ${likely(best)} (${pct(best)})`;
      const g = D.change, a = g && Date.parse(g.start), b = g && Date.parse(g.end), hrs = Math.round((c.t - now) / HOUR);
      const win = g && Math.abs(Date.parse(g.t) - c.t) <= 2 * HOUR && b > a ? `most likely between ${hm(a)} and ${hm(b)}` : '';
      $('next-w').textContent = [hrs >= 2 ? `in ${hrs} hours` : '', win].filter(Boolean).join(' · ');
    }

    // Runway 18 West: hours with flights only
    const r = fly.filter(h => ok(h.r)), t18 = $('r18-t'), s18 = $('r18-s');
    $('r18').hidden = !r.length;
    if (r.length) {
      const low = r.reduce((a, b) => (b.r < a.r ? b : a)), first = r.find(h => h.r < 0.5);
      t18.className = 'big state' + (low.r < 0.8 ? ' warn' : '');
      if (low.r >= 0.8) { t18.innerHTML = CHECK + '<span>Open</span>'; s18.textContent = 'for the next 48 hours' + (1 - low.r >= 0.02 ? ` · closure risk ${pct(1 - low.r)} at the most` : ''); }
      else if (first) { t18.textContent = 'Likely to close'; s18.textContent = `${rel(first.t, now)} ${hm(first.t)} · ${pct(1 - low.r)} chance`; }
      else { t18.textContent = 'May close'; s18.textContent = `${rel(low.t, now)} around ${hm(low.t)} · ${pct(1 - low.r)} chance`; }
      $('r18-n').textContent = D.dep18 ? `Up to ${D.dep18} take-offs an hour use it. Strong north wind closes it.` : '';
    }
    paths(d0, i < 0 ? null : dir(fly[i]), r.length ? r[0].r >= 0.5 : true);
  }

  // ---- the next hours on one time axis
  const X = k => (k / H.length * 100).toFixed(3) + '%';
  function blocks(kind) { const s = []; H.forEach((h, k) => { const kd = kind(h), b = s[s.length - 1]; if (b && b.kind === kd) b.n++; else s.push({ kind: kd, i: k, n: 1 }); }); return s; }
  function band(el, segs, paint) {
    el.querySelectorAll('.seg').forEach(e => e.remove());
    for (const s of segs) { const e = document.createElement('div'); e.className = 'seg'; e.style.left = `calc(${X(s.i)} + 1.5px)`; e.style.width = `calc(${X(s.n)} - 3px)`; paint(e, s); el.appendChild(e); }
  }
  function timeline(now) {
    H = ALL.filter(h => h.t + HOUR > now); if (!H.length) H = ALL;
    const lead = H.findIndex(h => !night(h.t)); if (lead > 0 && lead <= 2 && span === 48) H = H.slice(lead);   // a night that is almost over is not drawn
    H = H.slice(0, span);
    $('tl-k').textContent = `Next ${span} hours`;
    const N = H.length || 1, shade = h => Math.round(32 + 68 * Math.min(Math.max((sure(h) - 0.5) / 0.45, 0), 1));   // full colour from 95 % sure, a third of it at a coin flip
    // our direction: one block per stretch of one direction, pale where it is less sure; the night is a low grey block
    const segs = blocks(h => night(h.t) ? 'n' : dir(h) === 25 ? 'w' : 'e');
    band($('l-d'), segs, (e, s) => {
      if (s.kind === 'n') { e.classList.add('n'); if (s.n / N >= 0.07) e.innerHTML = MOON; return; }   // the night says so itself
      e.dataset.d = s.kind === 'w' ? 25 : 7;
      const stop = k => `color-mix(in srgb,var(--dc) ${shade(H[k])}%,var(--bg)) ${((k - s.i + 0.5) / s.n * 100).toFixed(1)}%`;
      e.style.background = s.n > 1 ? `linear-gradient(90deg,${Array.from({ length: s.n }, (_, j) => stop(s.i + j)).join(',')})` : `color-mix(in srgb,var(--dc) ${shade(H[s.i])}%,var(--bg))`;
    });
    const marks = []; let last = d0;
    for (const s of segs) { if (s.kind === 'n') continue; const d = s.kind === 'w' ? 25 : 7; if (d !== last && s.i > 0) marks.push([s.i / N, hm(H[s.i].t)]); last = d; }
    $('marks').innerHTML = marks.filter(([x], k) => !k || x - marks[k - 1][0] > 0.16).map(([x, t]) => `<i style="left:${Math.min(Math.max(x, 0.06), 0.94) * 100}%">${t}</i>`).join('');
    // how sure: one curve, coloured by the direction it is sure of; the higher, the surer (top 100 %, bottom a coin flip).
    // Where the direction turns the curve touches the bottom, so the two colours meet there
    const y = v => (100 - (v - 0.5) * 2 * 96).toFixed(1), lp = $('l-ps'), runs = [];
    H.forEach((h, k) => { const d = dir(h), r = runs[runs.length - 1], x = k + 0.5;
      if (r && r.d === d) { r.p.push([x, sure(h)]); return; }
      if (r) { const a = H[k - 1].p, c = (k - 0.5) + (0.5 - a) / ((h.p - a) || 1e-9); r.p.push([c, 0.5]); runs.push({ d, p: [[c, 0.5], [x, sure(h)]] }); }
      else runs.push({ d, p: [[0, sure(h)], [x, sure(h)]] }); });
    if (runs.length) { const r = runs[runs.length - 1]; r.p.push([N, r.p[r.p.length - 1][1]]); }
    lp.setAttribute('viewBox', `0 0 ${N} 100`);
    lp.innerHTML = `<line class="zero" x1="0" x2="${N}" y1="100" y2="100"/>` + runs.map(r => { const l = r.p.map(([x, v]) => `${x.toFixed(2)},${y(v)}`).join(' L');
      return `<g data-d="${r.d}"><path class="area" d="M${r.p[0][0].toFixed(2)},100 L${l} L${r.p[r.p.length - 1][0].toFixed(2)},100Z"/><path class="line" d="M${l}"/></g>`; }).join('');
    // the official forecast: its direction, grey where it leaves the direction open
    band($('l-o'), blocks(h => night(h.t) ? 'n' : !ok(h.o) ? 'x' : h.o >= 0.75 ? 'w' : h.o <= 0.25 ? 'e' : 'q'), (e, s) => {
      if (s.kind === 'n') e.classList.add('n'); else if (s.kind === 'q') e.classList.add('q'); else if (s.kind === 'x') e.style.display = 'none'; else e.dataset.d = s.kind === 'w' ? 25 : 7; });
    // wind along the runways: up and blue from the east, down and green from the west
    const ev = H.map(east), top = Math.max(8, ...ev.map(v => Math.abs(v || 0))), lw = $('l-w');
    lw.setAttribute('viewBox', `0 0 ${N} 100`);
    lw.innerHTML = `<line class="zero" x1="0" x2="${N}" y1="50" y2="50"/>` + ev.map((v, k) => !ok(v) ? '' : `<rect x="${k + 0.1}" width="0.8" y="${(v >= 0 ? 50 - v / top * 46 : 50).toFixed(1)}" height="${Math.max(Math.abs(v) / top * 46, 1.5).toFixed(1)}" fill="${col(v >= 0 ? 7 : 25)}"/>`).join('');
    // Runway 18 West
    band($('l-r'), blocks(h => night(h.t) ? 'n' : !ok(h.r) ? 'x' : h.r >= 0.8 ? 'ok' : h.r >= 0.5 ? 'wa' : 'no'), (e, s) => { if (s.kind === 'x') e.style.display = 'none'; else e.classList.add(s.kind); });
    // the ruler: a tick for every hour, the time where there is room for it (every 1, 2, 3, 6 or 12 hours), the weekday at
    // midnight; the labelled hours run up through the lanes
    const W = ref.clientWidth, pxh = W / N, grid = $('grid'), axis = $('axis'), tw = parseFloat(getComputedStyle(axis).fontSize) * 2.6;   // tw: how wide "18:00" is
    const step = [1, 2, 3, 6, 12].find(s => s * pxh >= tw + 8) || 12;
    grid.style.left = axis.style.marginLeft = ref.offsetLeft + 'px'; grid.style.width = axis.style.width = W + 'px';
    let ticks = '', lines = ''; const labs = [];
    H.forEach((h, k) => { if (!k) return; const hh = hourIn(h.t, tz), x = (k / N * 100).toFixed(3), big = hh % step === 0;
      ticks += `<s style="left:${x}%"${big ? ' class="m"' : ''}></s>`;
      if (big) { lines += `<i style="left:${x}%"${hh ? '' : ' class="d"'}></i>`; labs.push({ x: k * pxh, t: hh ? hm(h.t) : wday(h.t), d: !hh }); } });
    const first = labs[0], keep = [];
    if (!first || first.x >= tw + 12 || !first.d) keep.push({ x: 0, t: H[0].t > now ? hm(H[0].t) : 'Now', l: 1 });   // the left end, unless a new day starts right there
    for (const l of labs) { const b = keep[keep.length - 1]; if (l.x > W - 18) continue; if (b && l.x - b.x < (b.l ? 1.5 * tw + 8 : tw + 8)) { if (!b.l || !l.d) continue; keep.pop(); l.l = l.x < 20; } keep.push(l); }
    grid.innerHTML = lines;
    axis.innerHTML = ticks + keep.map(l => `<i class="${l.l ? 'l' : ''}${l.d ? ' d' : ''}" data-x="${l.x.toFixed(0)}" style="left:${(l.x / W * 100).toFixed(3)}%">${l.t}</i>`).join('') + '<b class="tip" id="tip"></b>';
    const parts = segs.filter(s => s.kind !== 'n').map(s => `${NAME[s.kind === 'w' ? 25 : 7]} from ${rel(H[s.i].t, now)} ${hm(H[s.i].t)}`);
    $('lanes').setAttribute('aria-label', `The next ${N} hours: ` + parts.filter((p, k) => !k || p.split(' ')[0] !== parts[k - 1].split(' ')[0]).join(', then ') + '. Drag or use the arrow keys to read an hour.');
    read(sel);
  }
  // the values of one hour, written next to each lane's name (the first hour when nothing is picked)
  function read(k) {
    const now = Date.now(), h = H[k < 0 ? 0 : Math.min(k, H.length - 1)]; if (!h) return;
    const nt = night(h.t);
    $('when').textContent = k < 0 ? (h.t > now ? `${rel(h.t, now)} ${hm(h.t)}` : 'Now') : `${wdayL(h.t)} ${hm(h.t)}\u2013${hm(h.t + HOUR)}`;
    $('v-d').textContent = nt ? 'night, no flights' : NAME[dir(h)]; $('v-d').style.color = nt ? '' : col(dir(h));
    $('v-p').innerHTML = nt || !ok(h.p) ? '' : sureTxt(sure(h));
    $('v-o').textContent = !ok(h.o) ? 'none published' : h.o >= 0.75 ? 'West' : h.o <= 0.25 ? 'East' : 'open, a change is possible';
    $('v-w').textContent = wind(h);
    $('v-r').textContent = !ok(h.r) ? '' : nt ? 'night' : h.r >= 0.8 ? `open · ${pct(h.r)}` : h.r >= 0.5 ? `may close · ${pct(1 - h.r)}` : `likely closed · ${pct(1 - h.r)}`;
    const cur = $('cur'), tip = $('tip'), W = ref.clientWidth, n = H.length;
    cur.classList.toggle('on', k >= 0); tip.classList.toggle('on', k >= 0);
    if (k >= 0) { cur.style.transform = `translateX(${ref.offsetLeft + k / n * W}px)`; cur.style.setProperty('--hw', Math.max(W / n - 2, 0) + 'px');
      tip.textContent = hm(h.t); tip.style.left = `clamp(1.25rem,${(k / n * 100).toFixed(3)}%,calc(100% - 1.25rem))`; }
    const x = k / n * W, tw = parseFloat(getComputedStyle($('axis')).fontSize) * 2.6; $('axis').querySelectorAll('i').forEach(i => { const c = +i.dataset.x + (i.classList.contains('l') ? 16 : 0); i.style.visibility = k >= 0 && Math.abs(c - x) < tw + 12 ? 'hidden' : ''; });
  }
  const lanes = $('lanes'), ref = $('l-d');   // every lane is as wide as the direction lane: the time axis is measured on it
  const at = x => { const b = ref.getBoundingClientRect(); return Math.floor(Math.min(Math.max((x - b.left) / b.width, 0), 0.9999) * H.length); };
  const pickHour = k => { clearTimeout(off); sel = k; read(k); }, rest = () => { clearTimeout(off); sel = -1; read(-1); };
  // drag across the lanes: the cursor follows the finger and every lane reads out that hour. Letting go springs back to
  // now; whichever event the browser sends for the finger leaving (or none at all) ends the reading
  const letGo = e => { if (!held) return; held = false; if (!e || e.pointerType !== 'mouse') { clearTimeout(off); off = setTimeout(rest, 600); } };
  lanes.addEventListener('pointerdown', e => { held = true; try { lanes.setPointerCapture(e.pointerId); } catch (_) {} pickHour(at(e.clientX)); });
  lanes.addEventListener('pointermove', e => { if (e.pointerType === 'mouse' || held) pickHour(at(e.clientX)); });
  lanes.addEventListener('pointerup', letGo); lanes.addEventListener('lostpointercapture', letGo);
  addEventListener('touchend', () => letGo(), { passive: true }); addEventListener('touchcancel', () => letGo(), { passive: true });
  lanes.addEventListener('pointercancel', () => { held = false; rest(); });
  lanes.addEventListener('pointerleave', e => { if (e.pointerType === 'mouse') rest(); });
  lanes.addEventListener('keydown', e => { const s = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0; if (e.key === 'Escape') return rest(); if (!s) return; e.preventDefault(); pickHour(Math.min(Math.max(sel + s, 0), H.length - 1)); });
  lanes.addEventListener('blur', rest);
  const press = (box, attr, set) => box.addEventListener('click', e => { const b = e.target.closest('button'); if (!b) return;
    box.querySelectorAll('button').forEach(x => x.setAttribute('aria-pressed', x === b)); set(b.dataset[attr]); sel = -1; render(); });
  press($('pick'), 'n', v => { span = +v; }); press($('tz'), 'z', v => { tz = v; }); press($('gpick'), 'g', v => { gview = v; });

  // ---- where landings come from: the airport, the approach over the towns, the take-offs
  const M = ([la, lo]) => [(lo - 8.5706) * 71503, (la - 50.0333) * 111320];   // metres east / north of the airport
  const TOWNS = [['Flörsheim', 50.0136, 8.428, 'n'], ['Raunheim', 50.0098, 8.4535, 'e'], ['Rüsselsheim', 49.9899, 8.4225, 's'], ['Offenbach', 50.0956, 8.7761, 's'], ['Frankfurt', 50.1109, 8.6821, 'w']].map(([n, la, lo, side]) => ({ n, side, p: M([la, lo]) }));
  const RIVER = [[50.108, 8.78], [50.104, 8.74], [50.106, 8.69], [50.103, 8.65], [50.1, 8.58], [50.092, 8.545], [50.063, 8.53], [50.04, 8.5], [50.012, 8.47], [50.003, 8.44], [50.008, 8.4], [50.007, 8.33], [50.003, 8.275]].map(M);
  const FRAME = { 7: [-14600, -7600, 8400, 5800], 25: [-6000, -3800, 17000, 9600] };   // west, south, east, north (metres): the side landings come from
  function paths(od, then, open18) {
    const G = D.geo, sec = $('paths'); if (!G || !G.runways) { sec.hidden = true; return; }
    const BOX = FRAME[od];
    const W = BOX[2] - BOX[0], Hh = BOX[3] - BOX[1], P = ([x, y]) => `${((x - BOX[0]) / 10).toFixed(0)},${((BOX[3] - y) / 10).toFixed(0)}`;
    const head = (a, b) => { const L = Math.hypot(b[0] - a[0], b[1] - a[1]), u = [(b[0] - a[0]) / L, (b[1] - a[1]) / L], s = 420, q = [b[0] - u[0] * s * 1.5, b[1] - u[1] * s * 1.5];
      return `<path class="head" d="M${P([b[0] + u[0] * s * 0.4, b[1] + u[1] * s * 0.4])} L${P([q[0] - u[1] * s, q[1] + u[0] * s])} L${P([q[0] + u[1] * s, q[1] - u[0] * s])}Z"/>`; };
    let rw = '', app = '', dep = ''; const under = new Set();
    for (const r of G.runways) {
      rw += `<path class="rw" d="M${P(r.a)} L${P(r.b)}"/>`;
      if (r.ref === '18') { const s = r.a[1] < r.b[1] ? r.a : r.b, e = [s[0], s[1] - 2300]; if (open18) dep += `<path class="dep" d="M${P([s[0], s[1] - 300])} L${P(e)}"/>` + head(s, e); continue; }
      const [w, e] = r.a[0] < r.b[0] ? [r.a, r.b] : [r.b, r.a], L = Math.hypot(e[0] - w[0], e[1] - w[1]), u = [(e[0] - w[0]) / L, (e[1] - w[1]) / L];
      if (/C/.test(r.ref)) { const s = od === 25 ? w : e, k = od === 25 ? -1 : 1, b = [s[0] + u[0] * 2900 * k, s[1] + u[1] * 2900 * k]; dep += `<path class="dep" d="M${P([s[0] + u[0] * 350 * k, s[1] + u[1] * 350 * k])} L${P(b)}"/>` + head(s, b); continue; }
      // landings on the two outer runways: from the east when flying west, from the west when flying east
      const thr = od === 25 ? e : w, k = od === 25 ? 1 : -1, len = od === 25 ? 16500 : 11500, far = [thr[0] + u[0] * len * k, thr[1] + u[1] * len * k];
      app += `<path class="app" d="M${P(far)} L${P([thr[0] + u[0] * 700 * k, thr[1] + u[1] * 700 * k])}"/>` + head(far, [thr[0] + u[0] * 250 * k, thr[1] + u[1] * 250 * k]);
      for (const t of TOWNS) { const dx = t.p[0] - thr[0], dy = t.p[1] - thr[1], al = (dx * u[0] + dy * u[1]) * k, cr = Math.abs(dx * u[1] - dy * u[0]); if (al > 0 && al < len && cr < 1600) under.add(t.n); }
    }
    const shown = TOWNS.filter(t => (under.has(t.n) || t.n === 'Frankfurt') && t.p[0] > BOX[0] + 1500 && t.p[0] < BOX[2] - 1500 && t.p[1] > BOX[1] + 900 && t.p[1] < BOX[3] - 900);
    $('map').dataset.d = od;
    $('map').innerHTML = `<svg viewBox="0 0 ${W / 10} ${Hh / 10}" aria-hidden="true"><path class="water" d="M${RIVER.map(P).join(' L')}"/>` + (G.area ? `<path class="land" d="M${G.area.map(P).join(' L')}Z"/>` : '') + rw + app + dep
      + shown.map(t => `<circle class="town${under.has(t.n) ? ' on' : ''}" cx="${P(t.p).split(',')[0]}" cy="${P(t.p).split(',')[1]}" r="26"/>`).join('') + '</svg>'
      + shown.map(t => `<i class="${t.side}${under.has(t.n) ? ' on' : ''}" style="left:${(t.p[0] - BOX[0]) / W * 100}%;top:${(BOX[3] - t.p[1]) / Hh * 100}%">${t.n}</i>`).join('');
    const list = a => a.length > 1 ? a.slice(0, -1).join(', ') + ' and ' + a[a.length - 1] : a[0] || '', over = o => TOWNS.map(t => t.n).filter(n => (o === 25 ? ['Offenbach'] : ['Flörsheim', 'Raunheim', 'Rüsselsheim']).includes(n));
    $('map-s').textContent = `Landings come in from the ${od === 25 ? 'east' : 'west'}, over ${list(over(od))}. Take-offs head ${od === 25 ? 'west' : 'east'}${open18 ? ' and south' : ''}.`;
    $('map-n').textContent = then && then !== od ? `After the change: landings from the ${then === 25 ? 'east' : 'west'}, over ${list(over(then))}.` : '';
  }

  // how often it is right over the last 30, 90, 180 or 365 days (the longest by default): flights with the direction
  // right, up to 24 hours ahead, next to the official forecast. Days before the live record are replayed (forecasts
  // recomputed with what was known at the time, fra.dashboard.ledger) and the small print says so
  let gview = '';
  function quality() {
    const A = D.flights, L = D.leads || {}, whole = v => Math.round(v * 100);
    const R = (D.record && D.record.windows) || (A ? { 30: { g: Object.assign({ '1-24': A }, L), replay: false } } : {});
    const keys = Object.keys(R).sort((a, b) => a - b), sec = $('good'); sec.hidden = !keys.length; if (!keys.length) return;
    if (!R[gview]) gview = keys[keys.length - 1];
    const w = R[gview], h = w.g['1-24'];
    $('good-t').textContent = `${whole(h.acc)} of 100 flights`;
    $('good-s').textContent = `had the direction right, up to 24 hours ahead, over the last ${gview} days.` + (ok(h.prog) ? ` The official forecast: ${whole(h.prog)}.` : '');
    $('gpick').hidden = keys.length < 2;
    $('gpick').innerHTML = keys.map(k => `<button data-g="${k}" aria-pressed="${k === gview}">${k} days</button>`).join('');
    const lf = D.record && D.record.live_from, since = lf ? new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' }).format(Date.parse(lf + 'T12:00:00Z')) : '';
    $('good-n').textContent = w.replay && since ? `Live since ${since}. The days before are recomputed with the weather forecasts of that time.` : '';
    const rows = [['1', '1 hour ahead'], ['6', '6 hours'], ['24', '24 hours'], ['48', '48 hours']].filter(([k]) => w.g[k]);
    const one = v => ok(v) ? whole(v) + ' %' : '', win = (a, b) => ok(a) && (!ok(b) || a >= b) ? ' class="win"' : '';   // the better of the two in bold
    $('good-tab').innerHTML = rows.length ? '<tr><th>Flights right</th><th>This forecast</th><th>Official</th></tr>' + rows.map(([k, n]) => { const v = w.g[k]; return `<tr><td>${n}</td><td${win(v.acc, v.prog)}>${one(v.acc)}</td><td${win(v.prog, v.acc)}>${one(v.prog)}</td></tr>`; }).join('') : '';
  }

  // ---- light or dark: the system decides until the reader does; choosing what the system shows hands it back
  const root = document.documentElement, sysDark = matchMedia('(prefers-color-scheme:dark)');
  const dark = () => root.dataset.theme ? root.dataset.theme === 'dark' : sysDark.matches;
  function theme(set) {
    if (set) { const to = dark() ? 'light' : 'dark', own = to !== (sysDark.matches ? 'dark' : 'light');
      if (own) root.dataset.theme = to; else delete root.dataset.theme;
      try { if (own) localStorage.setItem('fra-theme', to); else localStorage.removeItem('fra-theme'); } catch (_) {} }
    const b = $('theme'), d = dark();
    b.innerHTML = d ? ICON.sun : ICON.moon; b.setAttribute('aria-label', d ? 'Light mode' : 'Dark mode'); b.title = d ? 'Light mode' : 'Dark mode';
    document.querySelectorAll('meta[name=theme-color]').forEach(m => { m.content = root.dataset.theme ? (d ? '#000000' : '#ffffff') : /dark/.test(m.media) ? '#000000' : '#ffffff'; });
  }
  $('theme').addEventListener('click', () => theme(true)); sysDark.addEventListener('change', () => theme()); theme();

  // ---- the hours on the whole screen. The page's own layer always works; where the browser can, it also hides its bars,
  // and a phone held upright turns the hours on their side. Back, Escape and the button all lead out
  const tl = $('tl'), fb = $('full');
  const isFull = () => tl.classList.contains('full');
  function full(on, viaBack) {
    if (on === isFull()) return;
    tl.classList.toggle('full', on); root.classList.toggle('lock', on);
    fb.innerHTML = on ? ICON.shrink : ICON.grow; fb.setAttribute('aria-label', on ? 'Leave full screen' : 'Full screen'); fb.title = on ? 'Leave full screen' : 'Full screen';
    if (on) {
      try { history.pushState({ full: 1 }, ''); } catch (_) {}
      const phone = matchMedia('(pointer:coarse)').matches && Math.min(screen.width, screen.height) < 600;
      try { const q = tl.requestFullscreen && tl.requestFullscreen({ navigationUI: 'hide' });
        if (q && q.then) q.then(() => { if (phone && screen.orientation && screen.orientation.lock) screen.orientation.lock('landscape').catch(() => {}); }).catch(() => {}); } catch (_) {}
    } else {
      try { if (screen.orientation && screen.orientation.unlock) screen.orientation.unlock(); } catch (_) {}
      if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
      if (!viaBack && history.state && history.state.full) history.back();
    }
    sel = -1; render(); requestAnimationFrame(render);
  }
  fb.addEventListener('click', () => full(!isFull()));
  addEventListener('popstate', () => full(false, true));
  document.addEventListener('fullscreenchange', () => { if (!document.fullscreenElement) full(false); else render(); });
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && isFull()) full(false); });
  fb.innerHTML = ICON.grow; fb.setAttribute('aria-label', 'Full screen'); fb.title = 'Full screen';

  function render() {
    const now = Date.now();
    answers(now); timeline(now); quality();
    // the forecast of issue hour t is published at about t + 30 min, the next one an hour later
    const g = Date.parse(D.generated), nextAt = Date.parse(D.issue) + 1.5 * HOUR, late = now > nextAt + 40 * 6e4, u = $('upd');
    u.className = late ? 'old' : '';
    u.textContent = late ? `Last update ${rel(g, now).toLowerCase()} ${hm(g)}. Newer forecasts are missing.` : `Updated ${hm(g)}. Next ${hm(nextAt)}.`;
  }
  render();
  addEventListener('resize', render);
  // a new forecast is published every hour; reload when it is due, and when the page comes back to the front. In full
  // screen a reload would throw the reader out of it, so there the new numbers are fetched and drawn in place
  const due = () => Date.parse(D.issue) + 1.5 * HOUR + 2 * 6e4 - Date.now();
  async function fresh() {
    if (!isFull()) return location.reload();
    try { const r = await fetch(location.href, { cache: 'no-store' }), m = r.ok && /<script type="application\/json" id="data">([\s\S]*?)<\/script>/.exec(await r.text()), d = m && JSON.parse(m[1]);
      if (d && d.issue && d.issue !== D.issue) { Object.keys(D).forEach(k => delete D[k]); Object.assign(D, d); ALL = hoursOf(D); }
    } catch (_) {}
    render();
  }
  const wait = () => setTimeout(() => { fresh(); wait(); }, Math.min(Math.max(due(), 5 * 6e4), 70 * 6e4));
  wait();
  document.addEventListener('visibilitychange', () => { if (!document.hidden) { if (due() < 0 && navigator.onLine !== false) fresh(); else render(); } });
})();
</script>
</body>
</html>
"""
