#!/usr/bin/env bash
set -euo pipefail

APP=/opt/service-management
TMP=/tmp/service-management-deploy
ARCHIVE=/tmp/service-management-release.tar.gz

mkdir -p "$TMP"
rm -rf "$TMP"/*
tar -xzf "$ARCHIVE" -C "$TMP"

mkdir -p "$APP" "$APP/data" "$APP/frontend"
if [ ! -f "$APP/.env" ]; then
  ADMIN_PASSWORD=$(python3 - <<'PY'
import secrets
print("Sm-" + secrets.token_urlsafe(18))
PY
)
  APP_SECRET_KEY=$(python3 - <<'PY'
import secrets
print(secrets.token_urlsafe(48))
PY
)
  cat > "$APP/.env" <<EOF
ADMIN_USERNAME=admin
ADMIN_PASSWORD=$ADMIN_PASSWORD
APP_SECRET_KEY=$APP_SECRET_KEY
DATABASE_PATH=./data/service_management.db
FRONTEND_ORIGINS=http://119.45.222.120:8888
SESSION_TTL_HOURS=12
LOGIN_MAX_FAILURES=5
LOGIN_LOCK_MINUTES=10
EOF
  chmod 600 "$APP/.env"
  echo "created initial env at $APP/.env"
else
  echo "preserved existing env at $APP/.env"
fi

rm -rf "$APP/backend" "$APP/frontend/dist" "$APP/deploy" "$APP/scripts" "$APP/docs"
cp -a "$TMP/backend" "$APP/"
cp -a "$TMP/deploy" "$APP/"
cp -a "$TMP/scripts" "$APP/"
cp -a "$TMP/docs" "$APP/"
cp -a "$TMP/README.md" "$APP/"
cp -a "$TMP/.env.example" "$APP/" 2>/dev/null || true
mkdir -p "$APP/frontend"
cp -a "$TMP/frontend/dist" "$APP/frontend/"

cd "$APP"
if ! python3 -m venv .venv; then
  apt-get update
  apt-get install -y python3-venv
  python3 -m venv .venv
fi

.venv/bin/python -m pip install --upgrade pip -i https://mirrors.aliyun.com/pypi/simple/ --trusted-host mirrors.aliyun.com
.venv/bin/pip install -r backend/requirements.txt -i https://mirrors.aliyun.com/pypi/simple/ --trusted-host mirrors.aliyun.com

cp "$APP/deploy/service-management.service" /etc/systemd/system/service-management.service
cp "$APP/deploy/nginx-service-management.conf" /etc/nginx/conf.d/service-management.conf
nginx -t
systemctl daemon-reload
systemctl enable service-management >/dev/null
systemctl restart service-management
systemctl reload nginx
sleep 2
systemctl is-active service-management
curl -fsS http://127.0.0.1:3008/api/health
curl -fsSI http://127.0.0.1:8888 | head -n 1
