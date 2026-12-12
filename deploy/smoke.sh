#!/bin/sh
# Use a fresh, disposable container without a public port, provider secrets or outbound access.
set -eu
image=${1:-brain-messages:local}
cid=$(docker run --rm --detach --network none \
  -e BRAIN_GATEWAY_AGENTS=claude,grok.chief-of-staff,codex "$image")
cleanup() {
  docker stop --time 20 "$cid" >/dev/null 2>&1 || true
}
trap cleanup EXIT
trap 'exit 1' INT TERM
check_gateway() {
  docker exec -i "$cid" python3 - "$1" <<'PY'
import json
import os
from pathlib import Path
import sys
import time
from urllib.request import Request, urlopen

url = "http://127.0.0.1:8080"
deadline = time.monotonic() + 210
while True:
    try:
        with urlopen(url + "/health", timeout=3) as response:
            if json.load(response)["alive"]:
                break
    except OSError:
        pass
    if time.monotonic() > deadline:
        sys.exit("Health timeout")
    time.sleep(1)

keys = json.loads((Path(os.environ["BRAIN_STATE_DIR"]) / "credentials.json").read_text())["agents"]
def call(actor, name, **args):
    message = {"jsonrpc":"2.0", "id":1, "method":"tools/call",
               "params":{"name": name, "arguments":args}}
    req = Request(url+"/mcp", data=json.dumps(message).encode(),
        headers={"Authorization":"Bearer "+keys[actor],"Content-Type":"application/json"})
    with urlopen(req, timeout=100) as response:
        result = json.load(response)["result"]
    assert not result.get("isError"), name
    return json.loads(result["content"][0]["text"])

if sys.argv[1] == "create":
    call("claude", "send_message", to=["grok.chief-of-staff"], kind="info",
         title="Synthetic smoke", body="Sample only.", id="first", thread_id="first")
assert call("codex","list_pages") == []
assert len(call("grok.chief-of-staff","list_pages")) == 1
assert call("grok.chief-of-staff","get_page",slug="agent-messages/first")["compiled_truth"] == "Sample only."
print("PASS: isolated HTTP mailbox", sys.argv[1])
PY
}
check_gateway create
docker restart --time 30 "$cid" >/dev/null
check_gateway restart
docker exec "$cid" /app/brain-messages doctor
