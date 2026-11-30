# Installs the forecast on Windows with one line. Open PowerShell (Start menu: type "PowerShell") and paste:
#
#     irm https://raw.githubusercontent.com/jonassneu/fraalliance-hackmeck/main/install.ps1 | iex
#
# It needs no administrator rights and no other software. What it does:
#   1. installs uv, the Python package manager, if it is not there (https://docs.astral.sh/uv/)
#   2. downloads this release and unpacks it to %LOCALAPPDATA%\Programs\FRA Forecast\app
#   3. creates the Python environment there (uv sync) and installs the model files of the release
#   4. puts "FRA Forecast" on the desktop, into the Start menu and into the Startup folder, starts the forecast
#      and opens the page (ops/background.py)
# Running it again updates the installation; its forecasts and record (app\data) stay.
# To remove it: Windows Settings > Apps > FRA Forecast > Uninstall.
#
# The setup program (FRA-Forecast-Setup.exe on the release page) does the same with a double click, without
# PowerShell and without downloading anything. It has no publisher's signature, so Windows warns before it starts
# and, where Smart App Control is on, does not start it at all; this line is the way for those machines.
#
# Environment variables, for tests and for machines without access to GitHub:
#   FRA_REF   a branch, tag or commit instead of the release
#   FRA_ZIP   the source archive as a local .zip file, instead of downloading it
#   FRA_NO_BROWSER=1   do not open the page at the end

& {
    $ErrorActionPreference = 'Stop'
    $ProgressPreference = 'SilentlyContinue'    # downloads are many times faster without the progress bar
    $ref = if ($env:FRA_REF) { $env:FRA_REF } else { 'v2.3' }
    $dir = Join-Path $env:LOCALAPPDATA 'Programs\FRA Forecast'
    $app = Join-Path $dir 'app'
    $python = Join-Path $app '.venv\Scripts\python.exe'
    $utf8 = $env:PYTHONUTF8
    try { [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12 } catch { }

    function Step($text) { Write-Host "`n$text" -ForegroundColor Cyan }
    # Run a program and stop if it fails. Where PowerShell captures the output (ISE, remote sessions, some build
    # systems), 'Stop' would take every line a program writes to its error stream, such as uv's progress, for a failure.
    function Run($what, $exe) {
        $ErrorActionPreference = 'Continue'
        & $exe @args
        if ($LASTEXITCODE -ne 0) { $ErrorActionPreference = 'Stop'; throw "$what failed (exit code $LASTEXITCODE)." }
    }

    if (Test-Path (Join-Path $dir 'unins000.exe')) {
        throw "FRA Forecast was installed here with the setup program. Update it with the newer setup program, or remove it first (Windows Settings > Apps)."
    }

    Step "FRA Forecast $ref"
    $uv = (Get-Command uv -ErrorAction SilentlyContinue).Source
    if (-not $uv) {
        Step 'Installing uv, the Python package manager'
        Invoke-RestMethod https://astral.sh/uv/install.ps1 | Invoke-Expression
        $uv = Join-Path $env:USERPROFILE '.local\bin\uv.exe'
        if (-not (Test-Path $uv)) { throw 'uv was not installed. See https://docs.astral.sh/uv/ and run this line again.' }
    }

    if (Test-Path $python) {
        Step 'Stopping the running forecast'
        Run 'Stopping the running forecast' $python (Join-Path $app 'ops\background.py') stop
    }

    Step 'Downloading'
    $tmp = Join-Path $env:TEMP ("fra-forecast-" + (Get-Random))
    New-Item -ItemType Directory -Path $tmp | Out-Null
    try {
        $zip = $env:FRA_ZIP
        if (-not $zip) {
            $zip = Join-Path $tmp 'source.zip'
            Invoke-WebRequest "https://github.com/jonassneu/fraalliance-hackmeck/archive/$ref.zip" -OutFile $zip -UseBasicParsing
        }
        Expand-Archive -LiteralPath $zip -DestinationPath $tmp
        $src = Get-ChildItem $tmp -Directory | Select-Object -First 1
        if (-not (Test-Path (Join-Path $src.FullName 'ops\background.py'))) { throw "The archive is not this project's source." }
        Remove-Item (Join-Path $src.FullName 'site') -Recurse -Force    # a page of the day of the release; this installation draws its own
        New-Item -ItemType Directory -Path $app -Force | Out-Null
        # an update: the program files of the version before go, the data, the page and the Python environment stay
        Get-ChildItem $app -Force | Where-Object { $_.Name -notin 'data', 'site', '.venv' } | Remove-Item -Recurse -Force
        Copy-Item (Join-Path $src.FullName '*') $app -Recurse -Force
    }
    finally {
        Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
    }

    Push-Location $app
    try {
        $env:PYTHONUTF8 = '1'
        Step 'Python environment (about 500 MB; a few minutes the first time)'
        Run 'Creating the Python environment' $uv sync --frozen --no-dev
        Step 'Model files'
        Run 'Installing the model files' $python -m ops.install --no-test --quiet
        Step 'Shortcuts and start'
        Run 'Starting the forecast' $python -m ops.background setup
        Run 'Opening the page' $python -m ops.background open
    }
    finally {
        Pop-Location
        $env:PYTHONUTF8 = $utf8
    }
    Write-Host "`nInstalled. The page opens in the browser; the first forecast appears there by itself." -ForegroundColor Green
    Write-Host 'Later: "FRA Forecast" on the desktop or in the Start menu. Remove: Windows Settings > Apps.'
}
