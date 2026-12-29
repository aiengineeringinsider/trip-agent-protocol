"""Send one raw MCP request to two servers. No handshake, no session."""
import os
import subprocess
import sys
import time

import httpx
from dotenv import load_dotenv

load_dotenv()

BODY = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
    "name": "airport_forecast", "arguments": {"place": "Austin, TX"},
    "_meta": {"io.modelcontextprotocol/protocolVersion": "2026-07-28",
              "io.modelcontextprotocol/clientInfo": {"name": "raw", "version": "1"},
              "io.modelcontextprotocol/clientCapabilities": {}}}}
HEADERS = {"MCP-Protocol-Version": "2026-07-28", "Mcp-Method": "tools/call",
           "Mcp-Name": "airport_forecast",
           "Authorization": f"Bearer {os.environ['SERVICE_TOKEN']}",
           "Accept": "application/json, text/event-stream"}

servers = [subprocess.Popen([sys.executable, "travel_server.py", port],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
           for port in ("8011", "8012")]
try:
    time.sleep(4)
    bare = {k: v for k, v in HEADERS.items() if k != "Authorization"}
    print("no token:", httpx.post("http://127.0.0.1:8011/mcp", json=BODY,
                                  headers=bare).status_code)
    for port in (8011, 8012):
        reply = httpx.post(f"http://127.0.0.1:{port}/mcp", json=BODY,
                           headers=HEADERS, timeout=30)
        forecast = reply.json()["result"]["structuredContent"]
        print(port, reply.status_code, forecast["airport"], "ends", forecast["ends"],
              "session:", reply.headers.get("mcp-session-id"))
finally:
    for server in servers:
        server.terminate()
