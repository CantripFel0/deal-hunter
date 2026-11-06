# Makes Deal Hunter start silently (no window) when you log in to Windows,
# so the twice-daily checks happen without you remembering to open it.
# Undo: delete "Deal Hunter.lnk" from shell:startup.
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
if (-not (Test-Path "$root\.venv\Scripts\pythonw.exe")) {
    Write-Host "Run run.ps1 once first to set up the environment."; exit 1
}
$startup = [Environment]::GetFolderPath("Startup")
$shell = New-Object -ComObject WScript.Shell
$lnk = $shell.CreateShortcut("$startup\Deal Hunter.lnk")
$lnk.TargetPath = "$root\.venv\Scripts\pythonw.exe"
$lnk.Arguments = "-m uvicorn app.main:app --host 127.0.0.1 --port 8765"
$lnk.WorkingDirectory = $root
$lnk.Description = "Deal Hunter background checker"
$lnk.Save()
Write-Host "Installed. Deal Hunter will start at login. Open http://127.0.0.1:8765/ any time."
