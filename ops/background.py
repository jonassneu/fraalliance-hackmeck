"""The service without a terminal window, for a desktop installation on Windows (the setup program or install.ps1).

    pythonw -m ops.background start      start the service if it is not running
    pythonw -m ops.background open       the same, then open the page in the browser
    pythonw -m ops.background stop       stop it
    python  -m ops.background status     one line of JSON: running or not, the port, the address of the page
    python  -m ops.background setup      Windows, used by install.ps1: shortcuts and the entry in Windows' list of
                                         apps, then start
    pythonw -m ops.background remove     Windows, the "Uninstall" of that entry: stop, take the shortcuts and the
                                         installation away [--keep-data | --delete-data: do not ask]

Both ways of installing on Windows put `open` on the desktop and into the Start menu and `start` into the Startup
folder, so the forecast runs whenever the user is signed in: the setup program (ops/windows/setup.iss) does it itself,
install.ps1 calls `setup`. pythonw has no console, so nothing appears on the screen.

`start` launches one hidden process (`run`) and returns. That process holds the lock data/service.lock for as long as
it lives, writes its process ID and the port to data/service.json and runs ops.serve (the hourly job and the web page)
as its child; if ops.serve ends, it is started again a minute later. Everything runs at low priority, and all output
goes to data/service.log.

Port: 8080, or the next free one up to 8089 if another program has it. A later start takes the same port again.

A new installation has no forecast to show. Until ops.serve has made the first one (it starts at once), the page says
so and reloads by itself; if that run fails, the page shows why and when the next try is.
"""

import argparse
import html
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if not __package__:   # started as a file, as the shortcuts of `setup` do (they need no working directory then)
    sys.path.insert(0, str(ROOT))

from fra.portable import lock_nowait, unlock  # noqa: E402

DATA = ROOT / "data"
SITE = ROOT / "site"
ISSUED = DATA / "archive" / "issued"
RUNLOG = DATA / "archive" / "runs.jsonl"
LOCK = DATA / "service.lock"
STATE = DATA / "service.json"
LOG = DATA / "service.log"
PORTS = range(8080, 8090)
RESTART_S = 60
WINDOWS = os.name == "nt"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)       # a console nobody sees; children share it
LOW_PRIORITY = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)   # children inherit it
WAITING_MARK = "fra-first-forecast"
APP = "FRA Forecast"
APP_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\FRA Forecast"   # under HKEY_CURRENT_USER
REPO_URL = "https://github.com/jonassneu/fraalliance-hackmeck"


def note(msg):
    """One line into the service log."""
    DATA.mkdir(exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S}Z  {msg}\n")


def running():
    """True while a `run` process holds the lock."""
    if not LOCK.exists():
        return False
    with open(LOCK, "a+b") as f:
        try:
            lock_nowait(f)
        except BlockingIOError:
            return True
        unlock(f)
    return False


def state():
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def answers(port, timeout=0.5):
    """Does something accept connections on this port of this machine?"""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout):
            return True
    except OSError:
        return False


def port_free(port):
    # the connection test comes first: Windows lets a second program bind 127.0.0.1 next to one that listens on all
    # addresses, and would then send it the other program's local visitors
    if answers(port):
        return False
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def pick_port(last=None, free=port_free):
    """The port of the last start if it is free, else the first free one of PORTS; None if all are taken."""
    first = [last] if isinstance(last, int) and last in PORTS else []
    return next((p for p in first + [p for p in PORTS if p not in first] if free(p)), None)


def has_forecast():
    return any(ISSUED.glob("forecast_*.csv"))


def last_failure():
    """Why the newest hourly run issued no forecast: its error text, or None if there was no run or it worked."""
    try:
        rec = json.loads(RUNLOG.read_text(encoding="utf-8").splitlines()[-1])
    except (OSError, ValueError, IndexError):
        return None
    issue = (rec.get("steps") or {}).get("issue") or {}
    if issue.get("ok"):
        return None
    return dict(at=rec.get("run_utc"), error=str(issue.get("error") or "the forecast step did not run")[:300])


def waiting_page(failure=None):
    """The page of an installation without a forecast. It reloads every few seconds, so the real page takes its place
    as soon as the first hourly run has drawn it."""
    if failure:
        head = "The first forecast did not work yet"
        body = (f"<p>Next try: at minute 30 or 50 of the hour, whichever comes first. This page then updates by "
                f"itself.</p><p>The forecast needs internet access to the radar and weather services; behind a "
                f"company proxy, see <a href=\"{REPO_URL}/blob/main/SETUP.md#requirements\">the network part of the "
                f"setup guide</a>.</p>"
                f"<p class=\"s\">{html.escape(failure['error'])}<br>Log: {html.escape(str(LOG))}</p>")
    else:
        head = "The first forecast is being made"
        body = ("<p>It appears here by itself. This takes a few seconds as a rule; on a new computer the first one "
                "can take a few minutes.</p>")
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="refresh" content="5">
<meta name="{WAITING_MARK}" content="1">
<title>FRA Forecast</title>
<style>
:root{{color-scheme:light dark}}
body{{margin:0;min-height:100vh;display:grid;place-items:center;font:17px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;
background:#f5f5f7;color:#1d1d1f}}
main{{max-width:30em;padding:2em;text-align:center}}
h1{{font-size:1.7em;line-height:1.2;margin:0 0 .6em}}
p{{margin:.6em 0;color:#6e6e73}}
a{{color:#2a78d6}}
.s{{font-size:.8em;word-break:break-word}}
.dot{{width:.7em;height:.7em;border-radius:50%;background:#2a78d6;margin:0 auto 1.4em;animation:p 1.4s ease-in-out infinite}}
@keyframes p{{50%{{opacity:.25;transform:scale(.7)}}}}
@media (prefers-color-scheme:dark){{body{{background:#000;color:#f5f5f7}}p{{color:#a1a1a6}}}}
@media (prefers-reduced-motion:reduce){{.dot{{animation:none}}}}
</style>
</head>
<body><main><div class="dot"></div><h1>{head}</h1>{body}</main></body>
</html>
"""


def write_waiting_page(failure=None):
    SITE.mkdir(exist_ok=True)
    tmp = SITE / ".index.html.tmp"
    tmp.write_text(waiting_page(failure), encoding="utf-8")
    os.replace(tmp, SITE / "index.html")


def watch_first_forecast(poll_s=2):
    """Until the first forecast exists: keep the waiting page in step with the newest run, then draw the page at once.
    The hourly job draws it only at its end, after it has collected the radar hours, which can take minutes on a new
    installation. (A thread of `run`.)"""
    shown = None
    while not has_forecast():
        failure = last_failure()
        if failure != shown:
            write_waiting_page(failure)
            shown = failure
        time.sleep(poll_s)
    redraw_page()


def redraw_page():
    """After an update the page code may be newer than the page: draw the newest forecast again."""
    env = {**os.environ, "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1", "PYTHONUTF8": "1"}
    try:
        with open(LOG, "a", encoding="utf-8") as out:
            subprocess.run([sys.executable, "-m", "fra.dashboard"], cwd=ROOT, env=env, stdout=out,
                           stderr=subprocess.STDOUT, timeout=300)
    except (OSError, subprocess.SubprocessError) as ex:
        note(f"page not redrawn at start ({type(ex).__name__}: {ex}); the next hourly run does it")


def run():
    """The hidden process: holds the lock and keeps ops.serve running. Returns only if another one is running."""
    DATA.mkdir(exist_ok=True)
    lock = open(LOCK, "a+b")
    for attempt in range(20):   # `start` and `status` take the lock for a moment to see whether it is free
        try:
            lock_nowait(lock)
            break
        except BlockingIOError:
            time.sleep(0.1)
    else:
        return 0
    first = True
    while True:
        port = pick_port(state().get("port"))
        if port is None:
            note(f"no free port from {PORTS[0]} to {PORTS[-1]}; trying again in {RESTART_S} s")
            time.sleep(RESTART_S)
            continue
        tmp = STATE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(dict(pid=os.getpid(), port=port, started_utc=f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}")),
                       encoding="utf-8")
        os.replace(tmp, STATE)
        new = not has_forecast()
        if new:
            write_waiting_page(last_failure())
            threading.Thread(target=watch_first_forecast, daemon=True).start()
        note(f"starting the service on http://localhost:{port}/ (process {os.getpid()})")
        server = subprocess.Popen([sys.executable, "-m", "ops.serve", "--port", str(port), "--log", str(LOG)], cwd=ROOT,
                                  stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if first and not new:
            redraw_page()
        first = False
        code = server.wait()
        note(f"the service ended with exit code {code}; starting it again in {RESTART_S} s")
        time.sleep(RESTART_S)


def start(wait_s=60):
    """Start the hidden process unless one is running. 0 once it holds the lock."""
    if running():
        return 0
    exe = Path(sys.executable)
    if WINDOWS:   # pythonw has no console, and each child of a process without one would open its own window
        exe = exe.with_name("python.exe")
        kw = dict(creationflags=NO_WINDOW | LOW_PRIORITY | subprocess.CREATE_NEW_PROCESS_GROUP)
    else:
        kw = dict(start_new_session=True)
    env = {**os.environ, "PYTHONUTF8": "1"}
    subprocess.Popen([str(exe), "-m", "ops.background", "run"], cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True, **kw)
    deadline = time.monotonic() + wait_s
    while time.monotonic() < deadline:
        if running():
            return 0
        time.sleep(0.2)
    return 1


def stop(wait_s=30):
    """Stop the hidden process and everything it started. 0 if nothing runs afterwards."""
    if not running():
        return 0
    pid, port = state().get("pid"), state().get("port")
    if not isinstance(pid, int):
        return 1
    if WINDOWS:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, creationflags=NO_WINDOW)
    else:
        try:
            os.killpg(pid, signal.SIGTERM)
        except OSError:
            pass
    deadline = time.monotonic() + wait_s
    while time.monotonic() < deadline:
        # the lock is free when the hidden process is gone; its children end a moment later, and an update must not
        # find their files in use
        if not running() and not (isinstance(port, int) and answers(port, 0.2)):
            time.sleep(1)
            note("stopped")
            return 0
        time.sleep(0.2)
    return 1


def wait_page(wait_s=90):
    """The port once the web page answers, else None."""
    deadline = time.monotonic() + wait_s
    while time.monotonic() < deadline:
        port = state().get("port")
        if running() and isinstance(port, int) and answers(port):
            return port
        time.sleep(0.3)
    return None


def tell(text):
    """A message for the user: a window on Windows (pythonw has no console), else the terminal."""
    if WINDOWS:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "FRA Forecast", 0x30)
    else:
        print(text)


def open_page():
    start()
    port = wait_page()
    if port is None:
        tell(f"The forecast service did not start.\n\nDetails: {LOG}")
        return 1
    url = f"http://localhost:{port}/"
    if sys.stdout:
        print(url)
    if os.environ.get("FRA_NO_BROWSER"):   # installations by script, tests
        return 0
    # a browser that starts now keeps this process's folder as its own for as long as it runs, and Windows cannot
    # remove or rename a folder a program sits in: not the installation's
    os.chdir(Path.home())
    try:
        webbrowser.open(url)
    except OSError:   # no desktop, as in a remote session
        pass
    return 0


def status():
    on = running()
    st = state() if on else {}
    port = st.get("port")
    print(json.dumps(dict(running=on, pid=st.get("pid"), port=port, url=f"http://localhost:{port}/" if port else None,
                          page_answers=bool(port and answers(port)), has_forecast=has_forecast(), log=str(LOG))))
    return 0


def shortcut(path, target, arguments, workdir, icon, description=""):
    """Write a Windows shortcut (.lnk) with the shell's own IShellLinkW, called through ctypes."""
    import ctypes
    import uuid
    from ctypes import HRESULT, POINTER, byref, c_int, c_void_p, c_wchar_p

    def guid(text):
        return (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)

    def method(obj, index, *argtypes):   # entry `index` of the COM object's method table
        table = ctypes.cast(obj, POINTER(c_void_p))[0]
        return ctypes.WINFUNCTYPE(HRESULT, c_void_p, *argtypes)(ctypes.cast(table, POINTER(c_void_p))[index])

    ole32 = ctypes.OleDLL("ole32")
    ole32.CoInitialize(None)
    link, file = c_void_p(), c_void_p()
    ole32.CoCreateInstance(byref(guid("00021401-0000-0000-C000-000000000046")), None, 1,
                           byref(guid("000214F9-0000-0000-C000-000000000046")), byref(link))
    method(link, 20, c_wchar_p)(link, str(target))                 # SetPath
    method(link, 11, c_wchar_p)(link, arguments)                   # SetArguments
    method(link, 9, c_wchar_p)(link, str(workdir))                 # SetWorkingDirectory
    method(link, 17, c_wchar_p, c_int)(link, str(icon), 0)         # SetIconLocation
    method(link, 7, c_wchar_p)(link, description)                  # SetDescription
    method(link, 0, c_void_p, POINTER(c_void_p))(link, byref(guid("0000010b-0000-0000-C000-000000000046")),
                                                 byref(file))      # QueryInterface: IPersistFile
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    method(file, 6, c_wchar_p, c_int)(file, str(path), 1)          # Save
    method(file, 2)(file)                                          # Release
    method(link, 2)(link)


def shell_folder(csidl):
    import ctypes
    buf = ctypes.create_unicode_buffer(520)
    ctypes.windll.shell32.SHGetFolderPathW(None, csidl, None, 0, buf)
    return Path(buf.value)


def shortcuts():
    """{shortcut file: (action, description)} of an installation made by install.ps1."""
    programs = shell_folder(0x02) / APP
    opens = "Which way planes take off and land at Frankfurt Airport, for the next 48 hours"
    return {shell_folder(0x10) / f"{APP}.lnk": ("open", opens),        # the desktop
            programs / f"{APP}.lnk": ("open", opens),
            programs / f"Stop {APP}.lnk": ("stop", "Stops the forecast until the next sign-in or until it is opened again"),
            shell_folder(0x07) / f"{APP}.lnk": ("start", "")}          # Startup: at every sign-in


def setup():
    """After install.ps1 has put the files in place: shortcuts, the entry in Windows' list of apps, start."""
    if not WINDOWS:
        sys.exit("`setup` is for Windows; on Linux use ./install.sh --service (SETUP.md).")
    import tomllib
    import winreg
    pyw = Path(sys.executable).with_name("pythonw.exe")
    script, icon = Path(__file__).resolve(), ROOT / "ops" / "windows" / "fra.ico"
    for path, (action, text) in shortcuts().items():
        shortcut(path, pyw, f'"{script}" {action}', ROOT, icon, text)
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, APP_KEY) as key:
        for name, value in dict(DisplayName=APP, DisplayVersion=version, Publisher="jonassneu", URLInfoAbout=REPO_URL,
                                InstallLocation=str(ROOT), DisplayIcon=str(icon),
                                UninstallString=f'"{pyw}" "{script}" remove',
                                QuietUninstallString=f'"{pyw}" "{script}" remove --keep-data').items():
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
        for name in ("NoModify", "NoRepair"):
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, 1)
    print(f"{APP} is on the desktop and in the Start menu; it starts with every sign-in.")
    return start()


def installed_here():
    """Is this folder the installation `setup` registered? `remove` deletes it, so it must be sure."""
    if not WINDOWS or (ROOT / ".git").exists():
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, APP_KEY) as key:
            return Path(winreg.QueryValueEx(key, "InstallLocation")[0]) == ROOT
    except OSError:
        return False


def remove(delete_data=None):
    """Take an installation made by install.ps1 away. delete_data None: ask whether its forecasts and record go too."""
    if not installed_here():
        tell(f"{ROOT} was not installed with install.ps1, so nothing is removed here.")
        return 1
    import ctypes
    import winreg
    if delete_data is None:   # Yes / No, No preselected
        delete_data = ctypes.windll.user32.MessageBoxW(
            None, "Also delete the forecasts and the record this installation has collected?\n\n"
                  "No keeps them in the installation folder, for a later installation.", f"Remove {APP}", 0x124) == 6
    if stop():
        tell(f"{APP} is running and could not be stopped. Sign out of Windows and in again, then remove it once more.")
        return 1
    for path in shortcuts():
        path.unlink(missing_ok=True)
    try:
        (shell_folder(0x02) / APP).rmdir()
    except OSError:
        pass
    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, APP_KEY)
    # this process runs from the folder it removes: a small batch file does it a moment later
    lines = ["@echo off", "chcp 65001 >nul", "ping -n 4 127.0.0.1 >nul",
             f'for /d %%d in ("{ROOT}\\*") do if /i not "%%~nxd"=="data" rmdir /s /q "%%d"',
             f'del /f /q "{ROOT}\\*" 2>nul',
             *([f'rmdir /s /q "{ROOT}"'] if delete_data else []),
             f'rmdir "{ROOT}" 2>nul', f'rmdir "{ROOT.parent}" 2>nul', 'del "%~f0"']
    batch = Path(os.environ["TEMP"]) / "fra-forecast-remove.cmd"
    batch.write_text("\n".join(lines) + "\n", encoding="utf-8")
    subprocess.Popen(["cmd", "/c", str(batch)], cwd=os.environ["TEMP"], creationflags=NO_WINDOW,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("action", choices=["start", "open", "stop", "status", "run", "setup", "remove"])
    ap.add_argument("--keep-data", action="store_true", help="remove: keep the forecasts and the record, without asking")
    ap.add_argument("--delete-data", action="store_true", help="remove: delete them too, without asking")
    a = ap.parse_args(argv)
    if a.action == "remove":
        return remove(True if a.delete_data else False if a.keep_data else None)
    return dict(start=start, open=open_page, stop=stop, status=status, run=run, setup=setup)[a.action]()


if __name__ == "__main__":
    sys.exit(main())
