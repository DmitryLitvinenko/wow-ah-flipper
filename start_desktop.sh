#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT_DIR"

# Stop any stale desktop backend server so the newest code always binds cleanly.
pkill -f "desktop/backend/server.py" 2>/dev/null || true
sleep 0.4

echo "Starting WoW AH Flipper Desktop v2.0..."
python3 desktop/backend/server.py --port 8741 &
API_PID=$!

cleanup() {
  kill "$API_PID" 2>/dev/null || true
}
trap cleanup EXIT

sleep 0.8
if [ -d "$ROOT_DIR/desktop/src-tauri/target/release/bundle/macos" ]; then
  open "$ROOT_DIR/desktop/src-tauri/target/release/bundle/macos/"*.app
else
  open "http://127.0.0.1:8741"
fi

echo "Backend running at http://127.0.0.1:8741 (Ctrl+C to stop)"
wait "$API_PID"
