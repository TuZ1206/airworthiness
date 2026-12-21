param(
    [ValidateSet('local', 'mock', 'deepseek')][string]$Mode = 'local',
    [switch]$Stop,
    [switch]$Evaluate,
    [switch]$NoBrowser,
    [switch]$PrepareOnly
)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$libraryPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if ($Stop) {
    $listener = Get-NetTCPConnection -State Listen -LocalAddress '127.0.0.1' -LocalPort 5000 -ErrorAction SilentlyContinue
    if (-not $listener) { Write-Host 'No local demo is running.'; return }
    $server = Get-CimInstance Win32_Process -Filter "ProcessId=$($listener.OwningProcess)"
    $parent = Get-CimInstance Win32_Process -Filter "ProcessId=$($server.ParentProcessId)"
    $exe = [regex]::Escape($libraryPython)
    $expected = '^"?' + $exe + '"?\s+scripts[\\/]start_phase5\.py(\s+--[a-z-]+)*\s*$'
    if ($server.CommandLine -notmatch ' scripts[\\/]start_phase5\.py(\s|$)' -or
        ($server.CommandLine -notmatch $expected -and $parent.CommandLine -notmatch $expected)) {
        throw 'Port 5000 does not belong to this local demo. No process was stopped.'
    }
    Stop-Process -Id $server.ProcessId -ErrorAction Stop
    Write-Host 'Local demo stopped.'
    return
}
if (-not (Test-Path -LiteralPath $libraryPython)) {
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Python 3.11+ is required.' }
    & $libraryPython -m pip install -e .
    if ($LASTEXITCODE -ne 0) { throw 'Could not install the project dependencies.' }
}
$env:PYTHONUTF8 = '1'
$env:AIRWORTHINESS_NAV_MODE = $Mode
$launchOptions = @()
if ($NoBrowser) { $launchOptions += '--no-browser' }
if ($Evaluate) { $launchOptions += '--evaluate' }
if ($PrepareOnly) { $launchOptions += '--prepare-only' }
& $libraryPython scripts/start_phase5.py @launchOptions
if ($LASTEXITCODE -ne 0) { throw 'Local navigation startup failed. See output above.' }
