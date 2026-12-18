#!/usr/bin/env bash
# ==============================================================================
# MOVIE MAGIC - Ubuntu EC2 Deployment Script
# Run on a fresh Ubuntu 22.04/24.04 EC2 instance with an attached IAM Role.
# ==============================================================================
set -euo pipefail

APP_DIR="/opt/movie_magic"
LOG_DIR="/var/log/movie_magic"

echo "[1/7] Updating system packages..."
sudo apt-get update -y
sudo apt-get install -y python3 python3-pip python3-venv nginx

echo "[2/7] Preparing application and log directories..."
sudo mkdir -p "$APP_DIR" "$LOG_DIR"
sudo chown -R ubuntu:www-data "$APP_DIR" "$LOG_DIR"

echo "[3/7] Copying project files to $APP_DIR..."
rsync -av --exclude 'venv' --exclude 'instance' --exclude '.git' ./ "$APP_DIR/"

echo "[4/7] Creating virtual environment and installing dependencies..."
python3 -m venv "$APP_DIR/venv"
"$APP_DIR/venv/bin/pip" install --upgrade pip
"$APP_DIR/venv/bin/pip" install -r "$APP_DIR/requirements.txt"

if [ ! -f "$APP_DIR/.env" ]; then
  echo "[INFO] Creating .env from .env.example (edit with your SNS_TOPIC_ARN and SECRET_KEY!)"
  cp "$APP_DIR/.env.example" "$APP_DIR/.env"
  SECRET=$(python3 -c 'import secrets; print(secrets.token_hex(32))')
  sed -i "s|replace-with-a-long-random-hex-secret-key|$SECRET|" "$APP_DIR/.env"
  sed -i "s|DB_BACKEND=local|DB_BACKEND=dynamodb|" "$APP_DIR/.env"
fi

echo "[5/7] Creating DynamoDB tables and seeding initial catalog..."
cd "$APP_DIR"
"$APP_DIR/venv/bin/python" scripts/create_tables.py
"$APP_DIR/venv/bin/python" scripts/seed_data.py

echo "[6/7] Installing systemd service and Nginx config..."
sudo cp "$APP_DIR/deployment/gunicorn.service" /etc/systemd/system/movie_magic.service
sudo cp "$APP_DIR/deployment/nginx.conf" /etc/nginx/sites-available/movie_magic
sudo ln -sf /etc/nginx/sites-available/movie_magic /etc/nginx/sites-enabled/movie_magic
sudo rm -f /etc/nginx/sites-enabled/default

echo "[7/7] Starting services..."
sudo nginx -t
sudo systemctl daemon-reload
sudo systemctl enable --now movie_magic
sudo systemctl restart nginx

echo "Deployment complete! Verify with: curl -i http://localhost/health"
