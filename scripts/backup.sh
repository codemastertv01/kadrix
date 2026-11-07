#!/usr/bin/env bash
# data/ (SQLite, shifrlangan tokenlar) va config/ zaxirasi. .env ALOHIDA, xavfsiz joyda saqlang.
set -euo pipefail
cd "$(dirname "$0")/.."
DEST="${1:-backups}"
mkdir -p "$DEST"
STAMP=$(date +%Y%m%d-%H%M%S)
OUT="$DEST/factory-$STAMP.tar.gz"
TMP=$(mktemp -d)
mkdir -p "$TMP/data"
if [ -f data/factory.db ]; then
  uv run python - "$TMP/data/factory.db" <<'PY'
import sqlite3, sys
src = sqlite3.connect("data/factory.db"); dst = sqlite3.connect(sys.argv[1])
src.backup(dst); dst.close(); src.close()
PY
fi
cp -r config "$TMP/"
tar -czf "$OUT" -C "$TMP" .
rm -rf "$TMP"
ls -1t "$DEST"/factory-*.tar.gz | tail -n +31 | xargs -r rm --   # keep last 30
echo "Zaxira: $OUT"
