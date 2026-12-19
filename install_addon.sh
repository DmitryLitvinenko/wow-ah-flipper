#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
WOW_DIR="${1:-/Applications/World of Warcraft/_forever_}"
python3 -c "import sys; from ah_flipper.portfolio import install_wow_addon; res = install_wow_addon(sys.argv[1]); print(res); sys.exit(0 if res.get('ok') else 1)" "$WOW_DIR"
