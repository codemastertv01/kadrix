#!/usr/bin/env bash
# Fedora: systemd user timer o'rnatish
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
mkdir -p ~/.config/systemd/user
APP_DIR="$(cd "$DIR/../.." && pwd)"   # loyiha qaysi papkada bo'lsa, xizmat o'sha yerdan ishlaydi
for u in factory.service factory.timer factory-panel.service; do
  sed "s|@APP_DIR@|$APP_DIR|" "$DIR/$u" > ~/.config/systemd/user/"$u"
done
systemctl --user daemon-reload
systemctl --user enable --now factory.timer
if command -v cloudflared >/dev/null; then systemctl --user enable --now factory-panel.service; else echo "cloudflared yo'q: panel xizmati yoqilmadi (README)"; fi
# kompyuter login qilinmaganda ham ishlashi uchun:
loginctl enable-linger "$USER" || true
systemctl --user list-timers factory.timer
echo "Loglar: journalctl --user -u factory.service -f"
