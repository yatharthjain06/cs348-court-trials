#!/usr/bin/env bash
# One-time (and re-runnable) setup on a Google Compute Engine VM (Debian).
#   curl -sSL https://raw.githubusercontent.com/yatharthjain06/cs348-court-trials/main/deploy/setup.sh | bash
# Installs the app from GitHub and runs it with gunicorn on port 80.
set -euo pipefail

REPO=https://github.com/yatharthjain06/cs348-court-trials.git
APP_DIR="$HOME/cs348-court-trials"

echo "==> Installing system packages"
sudo apt-get update -y -q
sudo apt-get install -y -q python3-venv git sqlite3

echo "==> Getting the code"
if [ -d "$APP_DIR/.git" ]; then
  git -C "$APP_DIR" pull --ff-only
else
  git clone "$REPO" "$APP_DIR"
fi

cd "$APP_DIR/backend"
echo "==> Python environment"
python3 -m venv venv
venv/bin/pip install -q -r requirements.txt

if venv/bin/python -c "import sqlite3,sys; c=sqlite3.connect('court.db'); sys.exit(0 if c.execute(\"SELECT 1 FROM sqlite_master WHERE name='Trial'\").fetchone() else 1)"; then
  echo "==> Keeping existing court.db (data entered on the site is preserved)"
else
  echo "==> Creating the database from schema.sql"
  venv/bin/python -c "import sqlite3; sqlite3.connect('court.db').executescript(open('schema.sql').read())"
fi

echo "==> Installing the service"
sudo tee /etc/systemd/system/cs348.service > /dev/null <<UNIT
[Unit]
Description=CS348 court trials app (Flask + SQLite)
After=network.target

[Service]
User=$(id -un)
WorkingDirectory=$APP_DIR/backend
ExecStart=$APP_DIR/backend/venv/bin/gunicorn --workers 2 --threads 4 --bind 0.0.0.0:80 app:app
Restart=always
# lets a normal (non-root) user listen on port 80
AmbientCapabilities=CAP_NET_BIND_SERVICE

[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl daemon-reload
sudo systemctl enable --now cs348
sudo systemctl restart cs348
sleep 2
sudo systemctl --no-pager --lines=0 status cs348 | head -3

IP=$(curl -s -H "Metadata-Flavor: Google" \
  http://metadata.google.internal/computeMetadata/v1/instance/network-interfaces/0/access-configs/0/external-ip || true)
echo
echo "==> Done. Health check: $(curl -s http://localhost/api/health)"
echo "==> Your app: http://${IP:-EXTERNAL_IP}/"
