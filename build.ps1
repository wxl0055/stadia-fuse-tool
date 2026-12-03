<#
.SYNOPSIS
    Build StadiaBurn.exe (single file, bundles libusb and the driver package).

.DESCRIPTION
    Requires Python 3.10+ with: pyusb, libusb-package, pyinstaller.

        python -m venv .venv
        .\.venv\Scripts\python.exe -m pip install pyusb libusb-package pyinstaller
        powershell -ExecutionPolicy Bypass -File .\build.ps1 -Python .\.venv\Scripts\python.exe

    If PowerShell refuses to run this script, pass -ExecutionPolicy Bypass as shown above.
#>
[CmdletBinding()]
param(
    [string]$Python = 'python'
)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot

$libusb = & $Python -c "import libusb_package, sys; sys.stdout.write(str(libusb_package.get_library_path()))"
if (-not $libusb -or -not (Test-Path $libusb)) {
    throw 'libusb-1.0.dll not found. Run: pip install libusb-package'
}
Write-Host ("libusb: " + $libusb)

& $Python -m PyInstaller --noconfirm --clean --onefile --noconsole `
    --name StadiaBurn `
    --distpath "$root\dist" `
    --workpath "$root\build\work" `
    --specpath "$root\build" `
    --add-binary "$libusb;." `
    --add-data "$root\driver;driver" `
    "$root\src\stadia_burn.py"

$exe = Join-Path $root 'dist\StadiaBurn.exe'
if (-not (Test-Path $exe)) { throw "Build failed: $exe missing" }

New-Item -ItemType Directory -Force "$root\release" | Out-Null
Copy-Item $exe "$root\release\StadiaBurn.exe" -Force

$hash = (Get-FileHash $exe -Algorithm SHA256).Hash
$size = (Get-Item $exe).Length
Write-Host ''
Write-Host ("Output : " + (Join-Path $root 'release\StadiaBurn.exe'))
Write-Host ("Size   : " + $size + " bytes")
Write-Host ("SHA256 : " + $hash)
