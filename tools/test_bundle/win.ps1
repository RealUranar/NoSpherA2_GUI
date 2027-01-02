# Test a Windows zip from a fresh unzip: no uv or Python reachable, a path with a space.
# usage: powershell -File tools\test_bundle\win.ps1 [-Zip dist\nosgui-windows-x86_64.zip] [-Gbw src\nosgui\examples\epoxide\epoxide.gbw]
param(
    [string]$Zip = "$PSScriptRoot\..\..\dist\nosgui-windows-x86_64.zip",
    [string]$Gbw = "$PSScriptRoot\..\..\src\nosgui\examples\epoxide\epoxide.gbw"
)
$ErrorActionPreference = "Stop"
$Zip = (Resolve-Path $Zip).Path; $Gbw = (Resolve-Path $Gbw).Path
$Job = (Resolve-Path "$PSScriptRoot\job.py").Path
$Dir = Join-Path $env:TEMP "nos bundle test $PID"
New-Item -ItemType Directory $Dir | Out-Null
Expand-Archive $Zip $Dir
$B = Join-Path $Dir "nosgui-windows-x86_64"
$env:PATH = "$env:SystemRoot\System32"          # no uv, no python
foreach ($v in "PYTHONPATH","PYTHONHOME","VIRTUAL_ENV") { Remove-Item "env:$v" -ErrorAction SilentlyContinue }
if (Get-Command python, uv -ErrorAction SilentlyContinue) { throw "a python or uv is still on PATH" }
$py = "$B\python\python.exe"
$fail = $false
$env:NOSGUI_SETTINGS = "$Dir\settings.ini"       # never touch the owner's real settings

& $py -I -c "import nosgui.main, nosgui.worker, vtk, pyvista, PySide6.QtWidgets; print('imports ok')"
if ($LASTEXITCODE) { Write-Host "IMPORT FAILED"; $fail = $true }
& $py -I $Job "$B\nosphera2\NoSpherA2.dll" $Gbw
if ($LASTEXITCODE) { Write-Host "JOB FAILED"; $fail = $true }
$env:QT_QPA_PLATFORM = "offscreen"
& $py -I (Resolve-Path "$PSScriptRoot\smoke.py").Path "$B\nosphera2\NoSpherA2.dll" "$Dir\smoke scratch"
if ($LASTEXITCODE) { Write-Host "SMOKE FAILED"; $fail = $true }
Remove-Item env:QT_QPA_PLATFORM

# launcher detached, no redirection (a GUI that inherits a pipe hangs the caller)
$before = @(Get-Process pythonw -ErrorAction SilentlyContinue | ForEach-Object Id)
Start-Process "$B\NoSpherA2-GUI.cmd" -ArgumentList "`"$Gbw`""  # not minimised: the 3D view starts only in a window that is painted
$win = $null
for ($i = 0; $i -lt 60 -and -not $win; $i++) {
    Start-Sleep 1
    $win = Get-Process pythonw -ErrorAction SilentlyContinue |
        Where-Object { $before -notcontains $_.Id -and $_.MainWindowTitle -like "NoSpherA2*" } | Select-Object -First 1
}
if ($win) {
    Start-Sleep 15  # a crash in the 3D view's start came 7 s after the window
    $win.Refresh()
    if ($win.HasExited) { Write-Host "WINDOW DIED within 15 s"; $fail = $true }
    else { Write-Host "window '$($win.MainWindowTitle)' alive after 15 s"; Stop-Process $win -Force }
} else {
    Write-Host "NO WINDOW within 60 s"; $fail = $true
    Get-Process pythonw -ErrorAction SilentlyContinue | Where-Object { $before -notcontains $_.Id } | Stop-Process -Force
}
Start-Sleep 1
Remove-Item $Dir -Recurse -Force -ErrorAction SilentlyContinue
if ($fail) { exit 1 }
Write-Host "WIN BUNDLE OK"
