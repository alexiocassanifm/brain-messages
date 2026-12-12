#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
export PYTHONDONTWRITEBYTECODE=1
unset PYTHONOPTIMIZE BRAIN_CONFIG_JSON BRAIN_CONFIG_FILE BRAIN_MCP_URL BRAIN_READ_TOKEN BRAIN_STATE_DIR BRAIN_CLAUDE_BIN
python3 -m unittest discover -s tests
python3 scripts/test_inbox.py
python3 scripts/test_project_signup.py
./brain-messages demo
if [ "${1:-}" = --gbrain ]; then
  python3 scripts/test_gbrain.py
  python3 scripts/smoke_gateway.py
fi
