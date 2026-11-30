"""Install the forecast from a release: model files, a test forecast, optionally a background service.

    ./install.sh  or  install.cmd                 (= uv sync --frozen, then this module)
    uv run python -m ops.install [--bundle FILE_OR_URL] [--force] [--no-test]
    uv run python -m ops.install --service [--host 0.0.0.0] [--port 8080]     (Linux: systemd, Windows: Task Scheduler)
    uv run python -m ops.install --service --print                            (show the definition, install nothing)

1. Model bundle: downloads the release's model bundle (ops/release.json: URL and sha256), checks the sha256 and
   unpacks it into data/ (model files, variant registry, the airport geometry; ops/release_bundle.py). Files that already
   exist with other content are left alone and reported (--force replaces them). A bundle that is already installed
   is not downloaded again.
2. Test forecast: forecasts the current hour with the installed champion (python -m fra.archive --smoke), with the
   live inputs (radar, weather, the published prognosis), and prints the result. Nothing is written as an issued
   forecast.
3. With --service: runs ops/serve.py (the hourly job and the web page) in the background and starts it.
   Linux: writes ~/.config/systemd/user/fra-forecast.service. Without a login session user services stop;
   `sudo loginctl enable-linger $USER` keeps it running (printed, not run).
   Windows: registers the scheduled task "FRA Forecast", which starts with the machine under the current account,
   without a login and without a stored password, and restarts after a failure. Needs a terminal opened as
   Administrator. The output goes to data/service.log.
"""

import argparse
import getpass
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from xml.sax.saxutils import escape

import requests

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RELEASE = ROOT / "ops" / "release.json"
UNIT_NAME = "fra-forecast.service"
TASK_NAME = "FRA Forecast"
SERVICE_LOG = DATA / "service.log"
INSTALLER = "install.cmd" if os.name == "nt" else "./install.sh"
UA = {"User-Agent": "fra-od-install/2.0"}


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def installed_ok(version):
    """True if data/BUNDLE.json is this version and every file it lists is present with its sha256."""
    p = DATA / "BUNDLE.json"
    if not p.exists():
        return False
    m = json.loads(p.read_text())
    if m.get("version") != version:
        return False
    return all((ROOT / k).exists() and sha256_file(ROOT / k) == f["sha256"] for k, f in m["files"].items())


def fetch(src, dest):
    """Copy a local file or download a URL to dest (atomically)."""
    tmp = dest.with_suffix(dest.suffix + ".part")
    if "://" not in src:
        shutil.copyfile(src, tmp)
    else:
        print(f"downloading {src}")
        with requests.get(src, headers=UA, stream=True, timeout=(10, 120)) as r:
            r.raise_for_status()
            with open(tmp, "wb") as f:
                for b in r.iter_content(1 << 20):
                    f.write(b)
    os.replace(tmp, dest)
    return dest


def unpack(bundle, force=False):
    """Unpack the bundle into the repository (members under data/ only). Returns (written, kept, conflicts)."""
    with tarfile.open(bundle, "r:gz") as tar:
        members = [m for m in tar.getmembers() if m.isfile()]
        for m in tar.getmembers():
            parts = Path(m.name).parts
            if m.name.startswith("/") or ".." in parts or not parts or parts[0] != "data" or not (m.isfile() or m.isdir()):
                sys.exit(f"refusing bundle member {m.name!r}")
        with tempfile.TemporaryDirectory(dir=DATA) as tmp:
            tar.extractall(tmp, members=members, filter="data")
            man = json.loads((Path(tmp) / "data" / "BUNDLE.json").read_text())
            written, kept, conflicts = [], [], []
            for m in members:
                src, dst = Path(tmp) / m.name, ROOT / m.name
                if m.name in man["files"] and sha256_file(src) != man["files"][m.name]["sha256"]:
                    sys.exit(f"{m.name}: sha256 differs from the bundle manifest (damaged download?)")
                if dst.exists() and sha256_file(dst) == sha256_file(src):
                    kept.append(m.name)
                    continue
                if dst.exists() and not force and m.name != "data/BUNDLE.json":
                    conflicts.append(m.name)
                    continue
                dst.parent.mkdir(parents=True, exist_ok=True)
                if dst.exists():
                    dst.chmod(0o644)
                shutil.copyfile(src, dst)
                if "/archive/models/" in m.name:
                    dst.chmod(0o444)   # model files are frozen: a variant's files never change
                written.append(m.name)
    return written, kept, conflicts


RUNTIME_LIBS = ("vcomp140.dll", "msvcp140.dll")


def windows_runtime(system=None):
    """LightGBM's library for Windows needs two libraries of the Microsoft Visual C++ runtime. A Windows that never got
    that runtime has neither, and the forecast stops with "Could not find module ... lib_lightgbm.dll (or one of its
    dependencies)". scikit-learn ships both: where Windows has none, put copies next to LightGBM's library, the
    first place Windows looks. Returns the names copied."""
    from importlib.util import find_spec
    system = Path(system) if system else Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    lgb, skl = find_spec("lightgbm"), find_spec("sklearn")
    if lgb is None or skl is None:
        return []
    src, dest = Path(skl.origin).parent / ".libs", Path(lgb.origin).parent / "bin"
    copied = []
    for name in RUNTIME_LIBS:
        if dest.is_dir() and (src / name).exists() and not (dest / name).exists() and not (system / name).exists():
            shutil.copyfile(src / name, dest / name)
            copied.append(name)
    return copied


TEST_TIMEOUT_S = 900


def test_forecast(variant):
    """python -m fra.archive --smoke VARIANT -> the parsed SMOKE_RESULT of the variant (or None)."""
    env = {**os.environ, "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1",
           "PYTHONUTF8": "1"}
    try:
        r = subprocess.run([sys.executable, "-m", "fra.archive", "--smoke", variant], cwd=ROOT, env=env,
                           capture_output=True, encoding="utf-8", errors="replace", timeout=TEST_TIMEOUT_S)
    except subprocess.TimeoutExpired:   # seen close to it: 5 minutes for the very first run on a Windows laptop
        return dict(ok=False, error=f"no result within {TEST_TIMEOUT_S // 60} minutes. The first run on a new machine "
                                    f"is the slowest one; run the installer again.")
    line = next((x for x in r.stdout.splitlines() if x.startswith("SMOKE_RESULT ")), None)
    if line is None:
        print(r.stdout[-3000:], r.stderr[-3000:], sep="\n")
        return None
    return json.loads(line.split(" ", 1)[1]).get(variant)


def rebuild_page():
    """An update replaces site/index.html with the snapshot in the repository. Draw this installation's newest
    forecast again, so the page does not show an older one until the next hourly run. Nothing to do on a first
    installation. Returns the forecast file used, or None."""
    issued = sorted((DATA / "archive" / "issued").glob("forecast_*.csv"))
    if not issued:
        return None
    env = {**os.environ, "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1", "PYTHONUTF8": "1"}
    try:
        r = subprocess.run([sys.executable, "-m", "fra.dashboard", str(issued[-1])], cwd=ROOT, env=env,
                           capture_output=True, encoding="utf-8", errors="replace", timeout=300)
        err = (r.stderr or r.stdout or "").strip().splitlines()[-1:] if r.returncode else None
    except (OSError, subprocess.SubprocessError) as ex:
        err = [f"{type(ex).__name__}: {ex}"]
    if err is not None:
        print(f"The page was not rebuilt ({' '.join(err)[:200]}); the next hourly run does it.")
        return None
    print(f"The page shows this installation's newest forecast ({issued[-1].name}).")
    return issued[-1]


def describe(res):
    od = res["od_now"]
    side = {25: "west", 7: "east"}.get(od, "?")
    nc = res.get("next_change")
    p18 = min(res["p_rwy18_open"])
    return "\n".join([
        f"  issue hour             {res['issue']}",
        f"  current direction      OD {od:02d} ({side})",
        f"  P(OD 25 west) in 1 h   {100 * res['p25_lead1']:.1f} %",
        f"  P(OD 25 west) in 24 h  {100 * res['p25_lead24']:.1f} %",
        f"  next likely change     {nc or 'none within 48 h'}",
        f"  Runway 18 open         {'at least ' if p18 >= 0.5 else 'down to '}{100 * p18:.0f} % within 48 h",
        f"  model                  {res['model']} ({res['model_sha256']}), {res['s']} s",
    ])


def unit_text(host, port):
    py = Path(sys.executable)
    return f"""[Unit]
Description=FRA operating direction forecast: hourly forecast and web page (ops/serve.py)
Documentation=file://{ROOT}/SETUP.md
Wants=network-online.target
After=network-online.target

[Service]
WorkingDirectory={ROOT}
ExecStart={py} -m ops.serve --host {host} --port {port}
Restart=on-failure
RestartSec=60
Nice=10

[Install]
WantedBy=default.target
"""


def task_user():
    """The account the task runs under, as its SID. A name put together from the environment is not reliable: in an
    OpenSSH session on a machine outside a domain USERDOMAIN is WORKGROUP, and Task Scheduler refuses that account
    ("No mapping between account names and security IDs was done")."""
    try:
        out = subprocess.run(["whoami", "/user", "/fo", "csv", "/nh"], capture_output=True, text=True, check=True).stdout
        sid = out.strip().rsplit(",", 1)[-1].strip('"')
        if sid.startswith("S-1-"):
            return sid
    except (OSError, subprocess.SubprocessError):
        pass
    return f"{os.environ['USERDOMAIN']}\\{os.environ['USERNAME']}" if os.environ.get("USERDOMAIN") else getpass.getuser()


def task_xml(host, port):
    """Task Scheduler definition: starts with the machine, no time limit, restarted a minute after a failure."""
    user = task_user()
    args = f'-m ops.serve --host {host} --port {port} --log "{SERVICE_LOG}"'
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>FRA operating direction forecast: hourly forecast and web page (ops/serve.py)</Description>
  </RegistrationInfo>
  <Triggers>
    <BootTrigger><Enabled>true</Enabled></BootTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>{escape(user)}</UserId>
      <LogonType>S4U</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <RestartOnFailure>
      <Interval>PT1M</Interval>
      <Count>999</Count>
    </RestartOnFailure>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{escape(sys.executable)}</Command>
      <Arguments>{escape(args)}</Arguments>
      <WorkingDirectory>{escape(str(ROOT))}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"""


def install_task(host, port):
    path = DATA / "fra-forecast-task.xml"
    path.write_text(task_xml(host, port), encoding="utf-16")
    try:
        r = subprocess.run(["schtasks", "/Create", "/TN", TASK_NAME, "/XML", str(path), "/F"])
    finally:
        path.unlink()
    if r.returncode:
        sys.exit('Could not register the task. Open the terminal with "Run as administrator" and run '
                 "install.cmd --service again.")
    subprocess.run(["schtasks", "/Run", "/TN", TASK_NAME], check=True)
    print(f"registered and started the task {TASK_NAME!r} (starts with the machine)")
    print(f'  status:  schtasks /Query /TN "{TASK_NAME}" /V /FO LIST')
    print(f"  log:     {SERVICE_LOG}")
    print(f"  pages:   http://{'localhost' if host in ('127.0.0.1', '0.0.0.0') else host}:{port}/")
    return 0


def install_service(host, port, show_only=False):
    if show_only:
        print(task_xml(host, port) if os.name == "nt" else unit_text(host, port))
        return 0
    if os.name == "nt":
        return install_task(host, port)
    text = unit_text(host, port)
    if not shutil.which("systemctl"):
        sys.exit("systemctl not found: run `uv run python -m ops.serve` under your own process manager (SETUP.md).")
    path = Path.home() / ".config" / "systemd" / "user" / UNIT_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
    subprocess.run(["systemctl", "--user", "enable", "--now", UNIT_NAME], check=True)
    print(f"installed and started {path}")
    print(f"  status:  systemctl --user status {UNIT_NAME}")
    print(f"  log:     journalctl --user -u {UNIT_NAME} -f")
    print(f"  pages:   http://{'localhost' if host in ('127.0.0.1', '0.0.0.0') else host}:{port}/")
    print("  To keep it running without a login session (servers): sudo loginctl enable-linger $USER")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--bundle", help="model bundle: a local file or URL (default: the release in ops/release.json)")
    ap.add_argument("--any-bundle", action="store_true", help="accept a bundle whose sha256 is not the pinned one")
    ap.add_argument("--force", action="store_true", help="replace installed files that differ from the bundle")
    ap.add_argument("--no-test", action="store_true", help="skip the test forecast")
    ap.add_argument("--quiet", action="store_true", help="do not print how to start the service (for other installers)")
    ap.add_argument("--service", action="store_true", help="install and start the background service")
    ap.add_argument("--print", dest="show_only", action="store_true", help="with --service: print its definition only")
    ap.add_argument("--host", default="127.0.0.1", help="with --service: web server address (0.0.0.0 = network)")
    ap.add_argument("--port", type=int, default=8080, help="with --service: web server port")
    a = ap.parse_args(argv)
    if a.service and a.show_only:
        return install_service(a.host, a.port, show_only=True)

    rel = json.loads(RELEASE.read_text())
    version, b = rel["version"], rel["bundle"]
    DATA.mkdir(exist_ok=True)
    print(f"Model files {version}")
    if installed_ok(version) and not a.force and not a.bundle:
        print(f"  already installed ({DATA / 'BUNDLE.json'})")
    else:
        dl = DATA / "downloads"
        dl.mkdir(exist_ok=True)
        path = fetch(a.bundle or b["url"], dl / (Path(a.bundle).name if a.bundle and "://" not in a.bundle else b["name"]))
        digest = sha256_file(path)
        if digest != b["sha256"] and not a.any_bundle:
            sys.exit(f"{path}: sha256 {digest}\n  expected {b['sha256']} (ops/release.json). Damaged download, or a "
                     f"bundle of another release (--any-bundle accepts it).")
        written, kept, conflicts = unpack(path, force=a.force)
        print(f"  {len(written)} files written, {len(kept)} already in place")
        if conflicts:
            print("  NOT replaced (exist with other content; --force replaces them):")
            for c in conflicts:
                print(f"    {c}")
    reg = json.loads((DATA / "archive" / "variants.json").read_text())
    champ = next(v["name"] for v in reg["variants"] if v.get("role") == "champion" and v.get("enabled", True))
    if os.name == "nt":
        libs = windows_runtime()
        if libs:
            print(f"Microsoft runtime libraries this Windows does not have, copied from scikit-learn: {', '.join(libs)}")
    rebuild_page()

    if not a.no_test:
        print(f"\nTest forecast with {champ} (live inputs; nothing is issued) ...")
        print("  (seconds as a rule; the first run on a new machine can take a few minutes)", flush=True)
        res = test_forecast(champ)
        if not res or not res.get("ok"):
            print(f"  FAILED: {(res or {}).get('error', 'no result, see the output above')}")
            print("  Check the network access listed in SETUP.md (radar, weather, prognosis services).")
            return 1
        print(describe(res))
    if a.service:
        print()
        return install_service(a.host, a.port)
    if a.quiet:
        return 0
    print("\nInstalled. Start the service (hourly forecast + the web page on http://localhost:8080/):")
    print("  uv run python -m ops.serve")
    print(f"or in the background:  {INSTALLER} --service")
    return 0


if __name__ == "__main__":
    sys.exit(main())
