# Copies Deal Hunter to your Proxmox container and installs/updates it as a service.
# Usage:  .\deploy-to-lxc.ps1                 (defaults below)
#         .\deploy-to-lxc.ps1 -Ip 192.168.1.90 -TimeZone America/Chicago
# You'll be asked for the container's root password once.
# Re-run any time to push code updates; the server's database is never overwritten.
param(
    [string]$Ip = "192.168.1.90",
    [string]$TimeZone = "America/Chicago"
)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue) {
    Write-Host "Deal Hunter is still running on this PC. Close it first so the database copies cleanly." -ForegroundColor Yellow
    exit 1
}

Write-Host "Sending Deal Hunter to root@$Ip ..."
$remote = "rm -rf /tmp/dealhunter-src && mkdir -p /tmp/dealhunter-src && tar -xzf - -C /tmp/dealhunter-src && bash /tmp/dealhunter-src/deploy/install-linux.sh $TimeZone"
# cmd's pipe keeps the tar stream binary-safe (Windows PowerShell's pipe would corrupt it)
cmd /c "tar -czf - --exclude=.venv --exclude=__pycache__ app data deploy requirements.txt README.md | ssh -o StrictHostKeyChecking=accept-new root@$Ip `"$remote`""
if ($LASTEXITCODE -ne 0) {
    Write-Host ""
    Write-Host "Deploy failed (exit $LASTEXITCODE)." -ForegroundColor Red
    Write-Host "If it said 'Permission denied', root password login over SSH is off in the container."
    Write-Host "Fix it from the CT's Console in Proxmox, then re-run this script:"
    Write-Host "  sed -i 's/^#\?PermitRootLogin.*/PermitRootLogin yes/' /etc/ssh/sshd_config && systemctl restart ssh"
    exit 1
}
Write-Host ""
Write-Host "Done. Open http://${Ip}:8765/" -ForegroundColor Green
