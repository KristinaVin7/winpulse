param([string]$Python = 'python')
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    & $Python -m pip install -r requirements-build.txt
    if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }
    & $Python -m unittest -v
    if ($LASTEXITCODE -ne 0) { throw 'Tests failed' }
    & $Python collect_licenses.py build/runtime-licenses
    if ($LASTEXITCODE -ne 0) { throw 'License collection failed' }
    & $Python -m PyInstaller --noconfirm --clean --windowed --onefile --name WinPulse-Storage --icon assets/icon.ico --hidden-import win32com.shell.shell --hidden-import pythoncom --hidden-import pywintypes --hidden-import win32timezone --add-data 'LICENSE;.' --add-data 'assets;assets' --add-data 'build/runtime-licenses;licenses' storage_ui.py
    if ($LASTEXITCODE -ne 0) { throw 'EXE build failed' }
    New-Item -ItemType Directory -Force dist/WinPulse-Storage-0.3.0 | Out-Null
    Copy-Item dist/WinPulse-Storage.exe -Destination dist/WinPulse-Storage-0.3.0/WinPulse-Storage.exe
    $report = Join-Path $PWD 'dist/frozen-smoke.json'
    if (Test-Path -LiteralPath $report) { Remove-Item -LiteralPath $report }
    $process = Start-Process -FilePath 'dist/WinPulse-Storage-0.3.0/WinPulse-Storage.exe' -ArgumentList @('--self-test', $report) -PassThru -WindowStyle Hidden
    if (-not $process.WaitForExit(60000)) { $process.Kill(); throw 'Frozen self-test timed out' }
    if (-not (Test-Path -LiteralPath $report)) { throw 'Frozen self-test report missing' }
    if (-not ((Get-Content -LiteralPath $report -Raw | ConvertFrom-Json).success)) { throw "Frozen self-test failed; see $report" }
    & $Python collect_licenses.py dist/WinPulse-Storage-0.3.0/licenses
    if ($LASTEXITCODE -ne 0) { throw 'License collection failed' }
    Copy-Item README.md,LICENSE,THIRD-PARTY-NOTICES.md,RELEASE-NOTES.md,VALIDATION.md -Destination dist/WinPulse-Storage-0.3.0
    Compress-Archive -Path dist/WinPulse-Storage-0.3.0 -DestinationPath dist/WinPulse-Storage-0.3.0-windows-x64.zip -Force
    $hash = (Get-FileHash dist/WinPulse-Storage-0.3.0-windows-x64.zip -Algorithm SHA256).Hash.ToLowerInvariant()
    $exeHash = (Get-FileHash dist/WinPulse-Storage.exe -Algorithm SHA256).Hash.ToLowerInvariant()
    @("$hash  WinPulse-Storage-0.3.0-windows-x64.zip", "$exeHash  WinPulse-Storage.exe") | Set-Content dist/SHA256SUMS.txt -Encoding ascii
} finally {
    Pop-Location
}
