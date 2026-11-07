#!/usr/bin/env bash
# Fedora: systemd user timer o'rnatish
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
mkdir -p ~/.config/systemd/user
cp "$DIR/factory.service" "$DIR/factory.timer" ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now factory.timer
# kompyuter login qilinmaganda ham ishlashi uchun:
loginctl enable-linger "$USER" || true
systemctl --user list-timers factory.timer
echo "Loglar: journalctl --user -u factory.service -f"
