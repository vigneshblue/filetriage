#!/usr/bin/env bash
# Runs the regression tests for FileTriage.
#
#   tests/run.sh          # server (API) tests + browser (UI) tests
#   tests/run.sh api      # server tests only (~5 s)
#   tests/run.sh ui       # browser tests only (~60 s)
#   tests/run.sh window   # the real app window (needs pywebview; ~5 s)
#
# Everything happens on throwaway files in a temporary folder, with its own
# deleted-items log, free ports and a private headless Chrome profile. A few
# test files go through the real system Trash; they are removed again at the end.
# Exit code is 0 only if every check passed.
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/.." && pwd)   # project root: the app runs as `python3 -m filetriage`
WHAT=${1:-all}

# ---- requirements ----
CHROME=$(command -v google-chrome || command -v chromium || command -v chromium-browser || true)
missing=()
[ -n "$CHROME" ] || missing+=("google-chrome or chromium")
if [ "$WHAT" != api ]; then
  node -e 'process.exit(typeof WebSocket === "function" ? 0 : 1)' 2>/dev/null || missing+=("node 22+")
fi
if [ ${#missing[@]} -gt 0 ]; then echo "Missing: ${missing[*]}"; exit 2; fi

WORK=$(mktemp -d)
FX="$WORK/suite/fx"          # the UI tests expect this folder layout
STATE="$WORK/state"
SRV=""; CH=""
cleanup() {
  [ -n "$SRV" ] && kill "$SRV" 2>/dev/null
  [ -n "$CH" ] && kill "$CH" 2>/dev/null
  wait 2>/dev/null
  python3 -I "$HERE/clean_trash.py" "$STATE" "$FX" | tail -1
  rm -rf "$WORK"
}
trap cleanup EXIT
free_port() { python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])'; }
mkdir -p "$WORK/suite"
status=0

if [ "$WHAT" = all ] || [ "$WHAT" = api ]; then
  echo "== Server (API) tests"
  python3 "$HERE/make_fixture.py" "$FX"
  node "$HERE/paths_test.mjs" || status=1
  python3 "$HERE/api_test.py" "$ROOT" "$FX" "$STATE" "$(free_port)" || status=1
  python3 -I "$HERE/clean_trash.py" "$STATE" "$FX" >/dev/null
fi

if [ "$WHAT" = all ] || [ "$WHAT" = ui ]; then
  echo "== Browser (UI) tests"
  python3 "$HERE/make_fixture.py" "$FX"; rm -rf "$STATE"
  PORT=$(free_port); DEVTOOLS=$(free_port)
  (cd "$ROOT" && FILETRIAGE_STATE_DIR="$STATE" PORT=$PORT NO_BROWSER=1 exec python3 -m filetriage "$FX") > "$WORK/server.log" 2>&1 & SRV=$!
  "$CHROME" --headless=new --remote-debugging-port="$DEVTOOLS" --user-data-dir="$WORK/chrome" \
    --no-first-run --window-size=1400,900 about:blank > /dev/null 2>&1 & CH=$!
  for _ in $(seq 1 50); do   # wait for both to be ready
    grep -q "Open:" "$WORK/server.log" 2>/dev/null && curl -s "http://127.0.0.1:$DEVTOOLS/json/version" >/dev/null && break
    sleep 0.2
  done
  URL=$(grep -o 'http://[^ ]*' "$WORK/server.log" | head -1)
  node "$HERE/ui_test.mjs" "$URL" "$DEVTOOLS" "$FX" || status=1
  python3 -I "$HERE/clean_trash.py" "$STATE" "$FX" | tail -1   # now: the window test below starts a fresh log
fi

if [ "$WHAT" = all ] || [ "$WHAT" = window ]; then
  echo "== App window test"
  PY=${FILETRIAGE_PYTHON:-}
  [ -z "$PY" ] && [ -x "$ROOT/.venv/bin/python" ] && PY="$ROOT/.venv/bin/python"
  [ -z "$PY" ] && PY=python3
  if "$PY" -c 'import webview' 2>/dev/null; then
    python3 "$HERE/make_fixture.py" "$FX"; rm -rf "$STATE"
    "$PY" "$HERE/window_test.py" "$PY" "$ROOT" "$FX" "$STATE" || status=1
  else
    echo "  SKIPPED: pywebview not installed for $PY (see README)"
  fi
fi

[ $status -eq 0 ] && echo "ALL PASSED" || echo "SOME CHECKS FAILED"
exit $status
