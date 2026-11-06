#!/usr/bin/env bash
# Installs or updates Deal Hunter on Debian (run as root). Usage: install-linux.sh [Time/Zone]
# Safe to re-run: code is replaced, but an existing database and photos are never overwritten.
set -euo pipefail
SRC="$(cd "$(dirname "$0")/.." && pwd)"
APP=/opt/deal-hunter
TZ_NAME="${1:-}"

echo "==> Installing Python"
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3 python3-venv >/dev/null

if [ -n "$TZ_NAME" ] && [ -f "/usr/share/zoneinfo/$TZ_NAME" ]; then
  echo "==> Setting timezone to $TZ_NAME"
  ln -sf "/usr/share/zoneinfo/$TZ_NAME" /etc/localtime
  echo "$TZ_NAME" > /etc/timezone
fi

id dealhunter >/dev/null 2>&1 || useradd --system --home-dir "$APP" --shell /usr/sbin/nologin dealhunter
mkdir -p "$APP"

echo "==> Copying app"
rm -rf "$APP/app"
cp -r "$SRC/app" "$APP/"
cp "$SRC/requirements.txt" "$SRC/README.md" "$APP/"
find "$APP/app" -name __pycache__ -prune -exec rm -rf {} +

if [ ! -f "$APP/data/dealhunter.db" ] && [ -d "$SRC/data" ]; then
  echo "==> First install: bringing over your items and photos"
  cp -r "$SRC/data" "$APP/"
else
  echo "==> Keeping the existing database on this server"
fi
mkdir -p "$APP/data/uploads"

echo "==> Installing Python packages"
[ -x "$APP/.venv/bin/python" ] || python3 -m venv "$APP/.venv"
"$APP/.venv/bin/pip" install -q --disable-pip-version-check -r "$APP/requirements.txt"
chown -R dealhunter:dealhunter "$APP"

echo "==> Installing service"
cp "$SRC/deploy/dealhunter.service" /etc/systemd/system/dealhunter.service
systemctl daemon-reload
systemctl enable dealhunter >/dev/null 2>&1
systemctl restart dealhunter
sleep 2

if systemctl is-active --quiet dealhunter; then
  IP="$(hostname -I | awk '{print $1}')"
  echo
  echo "Deal Hunter is running: http://$IP:8765/"
  echo "Server time: $(date '+%a %I:%M %p %Z')  (checks follow this clock)"
else
  echo "Service failed to start. Recent log:"
  journalctl -u dealhunter -n 30 --no-pager
  exit 1
fi
if [ "$SRC" = /tmp/dealhunter-src ]; then rm -rf "$SRC"; fi  # only the upload bundle
