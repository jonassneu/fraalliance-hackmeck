"""Build the Windows setup program: dist/FRA-Forecast-Setup.exe.

    python ops\\windows\\build.py [--fast] [--no-setup] [--bundle FILE]

Runs on Windows, in a git checkout, with uv and Inno Setup 6.3 or newer installed. It needs no Python packages of its own.
The setup program installs the forecast with one double click: no git, no uv, no terminal, no administrator rights
(ops/windows/setup.iss says what it does on the user's machine). Everything it needs is inside:

    stage\\python   Python 3.12 as uv installs it (a build that runs from any folder), with the packages of uv.lock in
                   Lib\\site-packages. Left out: the test suites of the big packages, Tcl/Tk, pip, headers.
                   Added: the two Microsoft runtime libraries LightGBM needs and a new machine may not have
                   (vcomp140.dll, msvcp140.dll), from this machine.
    stage\\app      the tracked files of this checkout without the parts only a git checkout uses, plus the model files
                   of the release in data\\ (ops.install: downloaded, sha256 checked against ops/release.json)

--fast compresses lightly (a test build in a minute; the file is about twice as big). --no-setup stops after the
folder. --bundle takes the model files from a local file instead of downloading them.

Build it on a machine without Smart App Control, such as the runner of .github/workflows/windows-setup.yml: with it,
Windows can refuse single files of the unsigned Python, and the build stops at its import check.
"""

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
BUILD = ROOT / "build" / "windows"
STAGE = BUILD / "stage"
DIST = ROOT / "dist"
PYTHON = "3.12"
# tracked files that only matter in a git checkout, or that the installed program writes itself (site/)
NOT_IN_APP = (".github/", "site/", "web/", "submission/", "tests/", "install.sh", "install.cmd", ".gitignore",
              ".gitattributes")
# in the Python folder: not needed to run the forecast
PYTHON_EXTRAS = ("Lib/test", "Lib/idlelib", "Lib/turtledemo", "Lib/tkinter", "Lib/ensurepip", "Lib/site-packages/pip",
                 "tcl", "include", "libs", "Scripts")
PYTHON_EXTRA_FILES = ("DLLs/_tkinter*.pyd", "DLLs/tcl*.dll", "DLLs/tk*.dll", "Lib/site-packages/pip-*")
TESTS_OF = ("numpy", "pandas", "scipy", "sklearn", "matplotlib", "pyarrow", "lightgbm")
RUNTIME_DLLS = ("vcomp140.dll", "msvcp140.dll")
MODULES = ("numpy, pandas, pyarrow, pyarrow.parquet, scipy.stats, sklearn.linear_model, sklearn.ensemble, lightgbm, "
           "matplotlib, requests")
# longest path below the installation folder that still fits the classic 260-character limit with a long profile name:
# C:\Users\<30 characters>\AppData\Local\Programs\FRA Forecast\ is 70 characters
MAX_REL_PATH = 185


def sh(cmd, **kw):
    print("+", " ".join(str(c) for c in cmd), flush=True)
    return subprocess.run([str(c) for c in cmd], check=True, **kw)


def rmtree(p):
    """shutil.rmtree that also removes read-only files (the model files are)."""
    def retry(fn, path, _):
        os.chmod(path, 0o666)
        fn(path)
    if Path(p).exists():
        shutil.rmtree(p, onexc=retry)


def size_mb(p):
    return sum(f.stat().st_size for f in Path(p).rglob("*") if f.is_file()) / 1e6


def stage_python():
    # into the build folder only: no entry in the registry, no starter on the PATH of this machine
    env = {**os.environ, "UV_PYTHON_INSTALL_DIR": str(BUILD / "pythons"), "UV_PYTHON_INSTALL_REGISTRY": "0",
           "UV_PYTHON_INSTALL_BIN": "0"}
    sh(["uv", "python", "install", PYTHON], env=env)
    # the folder with the full version in its name (cpython-3.12.16-windows-x86_64-none), not uv's link to it
    homes = [d for d in (BUILD / "pythons").glob(f"cpython-{PYTHON}.*-windows-*") if (d / "python.exe").is_file()]
    if not homes:
        sys.exit(f"uv installed no Python {PYTHON} into {BUILD / 'pythons'}")
    home = max(homes, key=lambda d: [int(x) for x in d.name.split("-")[1].split(".")])
    print(f"Python from {home.name}")
    py = STAGE / "python"
    os.rename(home, py)
    for rel in PYTHON_EXTRAS:
        rmtree(py / rel)
    for pattern in PYTHON_EXTRA_FILES:
        for f in py.glob(pattern):
            rmtree(f) if f.is_dir() else f.unlink()
    return py / "python.exe"


def stage_packages(python):
    req = BUILD / "requirements.txt"
    sh(["uv", "export", "--frozen", "--no-dev", "--no-emit-project", "--format", "requirements-txt", "-o", req],
       cwd=ROOT, stdout=subprocess.DEVNULL)
    site = python.parent / "Lib" / "site-packages"
    sh(["uv", "pip", "install", "--python", python, "--target", site, "--no-deps", "--require-hashes",
        "--link-mode", "copy", "--compile-bytecode", "-r", req])
    before = size_mb(site)
    for pkg in TESTS_OF:
        for d in sorted((site / pkg).rglob("tests"), reverse=True):
            if d.is_dir():
                rmtree(d)
    rmtree(site / "pyarrow" / "include")
    for f in list(site.rglob("*.lib")) + list(site.rglob("*.pdb")):
        f.unlink()
    rmtree(site / "bin")    # command-line starters of the packages: they name this build folder
    print(f"packages: {before:.0f} MB, {size_mb(site):.0f} MB without tests, headers and link libraries")
    system32 = Path(os.environ["SystemRoot"]) / "System32"
    for name in RUNTIME_DLLS:
        src = system32 / name
        if not src.exists():
            sys.exit(f"{src} is missing: install the Microsoft Visual C++ Redistributable on this build machine")
        shutil.copyfile(src, python.parent / name)
    sh([python, "-c", f"import {MODULES}; print('packages import')"], cwd=BUILD,
       env={**os.environ, "PYTHONUTF8": "1"})


def stage_app(python, bundle):
    app = STAGE / "app"
    files = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True).stdout.decode().split("\0")
    for rel in filter(None, files):
        if rel.startswith(NOT_IN_APP) or not (ROOT / rel).is_file():
            continue
        (app / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, app / rel)
    env = {**os.environ, "PYTHONUTF8": "1"}
    sh([python, "-m", "ops.install", "--no-test", *(["--bundle", bundle] if bundle else [])], cwd=app, env=env)
    rmtree(app / "data" / "downloads")
    sh([python, "-m", "compileall", "-q", "fra", "ops"], cwd=app, env=env)
    return app


def check_paths():
    longest = max((p.relative_to(STAGE).as_posix() for p in STAGE.rglob("*")), key=len)
    print(f"longest path: {len(longest)} characters ({longest})")
    if len(longest) > MAX_REL_PATH:
        sys.exit(f"longer than {MAX_REL_PATH}: it would not fit under a long profile name")


def find_iscc():
    found = shutil.which("ISCC") or shutil.which("iscc")
    places = [os.environ.get("INNO_SETUP", ""), r"C:\Program Files (x86)\Inno Setup 6", r"C:\Program Files\Inno Setup 6",
              str(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6")]
    for d in places:
        if not found and d and (Path(d) / "ISCC.exe").exists():
            found = str(Path(d) / "ISCC.exe")
    if not found:
        sys.exit("ISCC.exe (Inno Setup) not found: install it from https://jrsoftware.org/isdl.php or set INNO_SETUP "
                 "to its folder")
    return found


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--fast", action="store_true", help="light compression, for a test build")
    ap.add_argument("--no-setup", action="store_true", help="prepare the folder only")
    ap.add_argument("--bundle", help="model files of the release as a local file (default: download)")
    a = ap.parse_args(argv)
    if os.name != "nt":
        sys.exit("The setup program is built on Windows (see .github/workflows/windows-setup.yml).")
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    rmtree(STAGE)
    rmtree(BUILD / "pythons")
    STAGE.mkdir(parents=True)
    python = stage_python()
    stage_packages(python)
    stage_app(python, a.bundle and str(Path(a.bundle).resolve()))
    check_paths()
    n = sum(1 for p in STAGE.rglob("*") if p.is_file())
    print(f"stage: {n} files, {size_mb(STAGE):.0f} MB ({STAGE})")
    if a.no_setup:
        return 0
    DIST.mkdir(exist_ok=True)
    sh([find_iscc(), "/Qp", f"/DAppVersion={version}", f"/DStage={STAGE}", f"/DOutDir={DIST}",
        *(["/DFast"] if a.fast else []), Path(__file__).with_name("setup.iss")])
    exe = DIST / "FRA-Forecast-Setup.exe"
    h = hashlib.sha256()
    with open(exe, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    print(f"{exe} (version {version}): {exe.stat().st_size / 1e6:.0f} MB, sha256 {h.hexdigest()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
