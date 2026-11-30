"""The forecast service in one process: the hourly job plus the web page.

    uv run python -m ops.serve [--port 8080] [--host 127.0.0.1] [--minute 30] [--backup DIR] [--log FILE]
                               [--no-web] [--once]

Every hour at minute 30 it runs these steps, each in its own process with a time limit; a failed step never stops
the next one:

    python -m fra.archive    issue the 48 h forecast of the champion in data/archive/variants.json, archive its
                             inputs, collect the flown direction from the radar, rebuild site/
    python -m fra.scoring    live record: every earlier forecast against the direction actually flown
    python -m fra.alerts     site/alerts.json: a switch within 12 h, a Runway 18 risk within 24 h
    python -m ops.backup     only with --backup DIR: a copy of data/archive outside the installation

At minute 50 it tries again if the forecast of the hour is still missing (a weather service down at :30). Started
after minute 30, it runs at once if the current hour has no forecast yet. Started before minute 30 it waits for :30,
unless the hour before has no forecast either (a new installation, or the machine was off): then it runs at once, so
the page is not empty or hours old. Why minute 30: the current direction is read from the last completely published
radar hour [t-2h, t-1h), complete about 75-80 min after its end (ops/README.md); a forecast made earlier in the hour
may see that hour incomplete.

The page in site/ (index.html) is served on http://HOST:PORT/, next to alerts.json for other systems. The default host
127.0.0.1 serves this machine only; --host 0.0.0.0 serves the network.
"""

import argparse
import functools
import http.server
import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
ISSUED = ROOT / "data" / "archive" / "issued"
RETRY_MINUTE = 50
STEPS = [  # (module, extra args, time limit in s)
    ("fra.archive", [], 40 * 60),
    ("fra.scoring", [], 10 * 60),
    ("fra.alerts", [], 5 * 60),
]
ENV = {**os.environ, "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1",
       "PYTHONUNBUFFERED": "1", "PYTHONUTF8": "1"}
INSTALLER = "install.cmd" if os.name == "nt" else "./install.sh"


def log(msg):
    print(f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S}Z  {msg}", flush=True)


def issued(hour):
    """Has the official forecast of this UTC hour been issued?"""
    return (ISSUED / f"forecast_{hour:%Y%m%dT%H}.csv").exists()


def run_chain(backup=None, out=None):
    """The hourly steps, in order; `out` takes their output (None: this terminal). {module: exit code or 'timeout'}."""
    steps = STEPS + ([("ops.backup", ["--dest", str(backup)], 10 * 60)] if backup else [])
    res = {}
    for mod, args, limit in steps:
        t0 = time.monotonic()
        try:
            r = subprocess.run([sys.executable, "-m", mod, *args], cwd=ROOT, env=ENV, timeout=limit, stdout=out,
                               stderr=subprocess.STDOUT if out else None)
            res[mod] = r.returncode
        except subprocess.TimeoutExpired:
            res[mod] = "timeout"
        log(f"{mod}: {res[mod]} ({time.monotonic() - t0:.0f} s)")
    return res


def run_at_start(now, minute, issued=issued):
    """Run the hourly steps right after the start? Yes if the current hour has no forecast and either its scheduled
    minute has passed or the hour before has none either (a new installation, or the machine was off)."""
    hour = now.replace(minute=0, second=0, microsecond=0)
    return not issued(hour) and (now.minute >= minute or not issued(hour - timedelta(hours=1)))


def next_event(now, minute, retry_minute=RETRY_MINUTE):
    """(time, kind) of the next scheduled run after `now`: kind 'run' at `minute`, 'retry' at `retry_minute`."""
    base = now.replace(second=0, microsecond=0)
    events = []
    for h in range(3):
        hour = base.replace(minute=0) + timedelta(hours=h)
        events.append((hour + timedelta(minutes=minute), "run"))
        if retry_minute is not None and retry_minute != minute:
            events.append((hour + timedelta(minutes=retry_minute), "retry"))
    return min(e for e in events if e[0] > now)


class Handler(http.server.SimpleHTTPRequestHandler):
    """Static files of site/; no caching, so a reader always gets the newest forecast, alerts and live record."""

    # fixed here: otherwise they come from the Windows registry, where for example .js can be text/plain
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, ".html": "text/html", ".css": "text/css",
                      ".js": "text/javascript", ".json": "application/json", ".svg": "image/svg+xml",
                      ".png": "image/png"}

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def log_message(self, *a):
        pass


class Server(http.server.ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"   # on Windows it would let two servers share the port without an error


def serve_web(host, port):
    httpd = Server((host, port), functools.partial(Handler, directory=str(SITE)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    shown = "localhost" if host in ("127.0.0.1", "0.0.0.0", "") else host
    log(f"web page: http://{shown}:{port}/   alerts for other systems: http://{shown}:{port}/alerts.json")
    return httpd


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--host", default="127.0.0.1", help="address of the web server (0.0.0.0 = the network)")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--minute", type=int, default=30, help="minute of the hourly run (default 30)")
    ap.add_argument("--backup", metavar="DIR", help="copy data/archive to DIR after every run (ops.backup)")
    ap.add_argument("--log", metavar="FILE", help="append all output to FILE (for services without a terminal)")
    ap.add_argument("--no-web", action="store_true", help="run the hourly job only")
    ap.add_argument("--once", action="store_true", help="run the hourly steps once and exit (for cron)")
    a = ap.parse_args(argv)
    if not (ROOT / "data" / "archive" / "variants.json").exists():
        sys.exit(f"No model installed: run {INSTALLER} first (SETUP.md).")
    out = open(a.log, "a", buffering=1, encoding="utf-8") if a.log else None
    if out:
        sys.stdout = sys.stderr = out
    if a.once:
        res = run_chain(a.backup, out)
        return 0 if res.get("fra.archive") == 0 else 1
    if not a.no_web:
        serve_web(a.host, a.port)
    if run_at_start(datetime.now(timezone.utc), a.minute):
        log("no forecast for this hour yet: running now")
        run_chain(a.backup, out)
    while True:
        t, kind = next_event(datetime.now(timezone.utc), a.minute)
        log(f"next {kind} at {t:%H:%M}Z")
        while (wait := (t - datetime.now(timezone.utc)).total_seconds()) > 0:
            time.sleep(min(wait, 60))
        if kind == "retry" and issued(t.replace(minute=0)):
            continue
        run_chain(a.backup, out)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        log("stopped")
