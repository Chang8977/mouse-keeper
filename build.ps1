# Build MouseKeeper (no console window)
#
#   .\build.ps1            default onedir: produces dist\MouseKeeper\
#   .\build.ps1 -OneFile   single file:    produces dist\MouseKeeper.exe
#
# onedir is the default rather than onefile because a onefile build unpacks
# itself into a temp directory at every launch, and that behaviour alone trips
# antivirus heuristics -- it is one of the main reasons PyInstaller output gets
# flagged as a trojan. onedir never unpacks, so false positives are far rarer
# and startup is faster. The cost is having to copy the whole folder around.
#
# This file is saved as UTF-8 *with BOM* on purpose: Windows PowerShell 5.1
# decodes a BOM-less .ps1 using the system ANSI codepage, which mangles
# non-ASCII text and can break quote pairing badly enough to fail parsing.

param(
    [switch]$OneFile
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Definition
$py = Join-Path $root ".venv\Scripts\python.exe"

if (-not (Test-Path $py)) {
    Write-Host "No virtual environment found, creating one ..." -ForegroundColor Yellow
    python -m venv (Join-Path $root ".venv")
    if ($LASTEXITCODE -ne 0) { throw "Could not create the virtual environment" }
}

# A source-only .venv may already exist without PyInstaller.
$ready = & $py -c @"
from importlib.metadata import distributions
packages = {d.name.lower(): d.version for d in distributions()}
pillow = int(packages.get('pillow', '0').split('.')[0])
print(int(packages.get('pyinstaller') == '6.21.0' and pillow >= 10))
"@
if ($LASTEXITCODE -ne 0 -or $ready -ne "1") {
    & $py -m pip install -r (Join-Path $root "requirements.txt") pyinstaller==6.21.0
    if ($LASTEXITCODE -ne 0) { throw "Build dependencies failed to install" }
}

Write-Host "Generating icon ..." -ForegroundColor Cyan
& $py -c "import sys; sys.path.insert(0, sys.argv[1]); from mouse_keeper.icon import export_ico; print(export_ico(sys.argv[2]))" $root (Join-Path $root "assets/app.ico")
if ($LASTEXITCODE -ne 0) { throw "Icon export failed" }

$mode = if ($OneFile) { "--onefile" } else { "--onedir" }
Write-Host "Building ($mode) ..." -ForegroundColor Cyan
& $py -m PyInstaller `
    --noconfirm `
    --clean `
    $mode `
    --noconsole `
    --name MouseKeeper `
    --icon (Join-Path $root "assets\app.ico") `
    --add-data "$(Join-Path $root 'assets\status-cat');assets\status-cat" `
    --add-data "$(Join-Path $root 'assets\tray');assets\tray" `
    --distpath (Join-Path $root "dist") `
    --workpath (Join-Path $root "build") `
    --specpath (Join-Path $root "build") `
    (Join-Path $root "main.py")

if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

$exe = if ($OneFile) {
    Join-Path $root "dist\MouseKeeper.exe"
} else {
    Join-Path $root "dist\MouseKeeper\MouseKeeper.exe"
}

if (Test-Path $exe) {
    $smoke = Start-Process -FilePath $exe -ArgumentList "--smoke-test" -WindowStyle Hidden -PassThru -Wait
    if ($smoke.ExitCode -ne 0) { throw "Packaged app smoke test failed" }
    $size = [math]::Round((Get-Item $exe).Length / 1MB, 1)
    Write-Host "`nDone: $exe  ($size MB)" -ForegroundColor Green
    if (-not $OneFile) {
        $total = [math]::Round(((Get-ChildItem (Split-Path $exe) -Recurse -File | Measure-Object Length -Sum).Sum) / 1MB, 1)
        Write-Host "Folder total $total MB -- move the whole folder if you relocate it." -ForegroundColor DarkGray
    }
    # Optional, machine-local: copy the build into an installed copy. Both files
    # are local only (not in the repository), so a normal checkout skips this.
    $installConfig = Join-Path $root ".mousekeeper-install-path"
    $syncScript = Join-Path $root "sync-install.ps1"
    if (-not $OneFile -and (Test-Path -LiteralPath $installConfig -PathType Leaf) -and
            (Test-Path -LiteralPath $syncScript -PathType Leaf)) {
        $installDir = (Get-Content -LiteralPath $installConfig -Raw).Trim()
        & $syncScript -SourceDir (Split-Path -Parent $exe) -InstallDir $installDir
    }
    Write-Host "Double-click to run; the icon appears in the system tray." -ForegroundColor Green
} else {
    Write-Host "Build failed, check the output above." -ForegroundColor Red
    exit 1
}
