"""A small MCP server for tests, with the bad habits its first argument names."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path


def say(**message: object) -> None:
    print(json.dumps({"jsonrpc": "2.0", **message}), flush=True)


def main() -> None:
    habit = sys.argv[1]
    with Path("starts").open("a") as starts:
        starts.write(f"{os.getpid()}\n")
    if habit == "stops":
        return
    if habit == "slow to start":
        time.sleep(0.5)
    for line in sys.stdin:
        asked = json.loads(line)
        if "id" not in asked:
            continue
        if asked["method"] == "initialize":
            say(id=asked["id"], result={"protocolVersion": "2025-06-18", "capabilities": {}})
            continue
        args = asked["params"]["arguments"]
        target = args.get("target", "")
        if target == "nonsense":
            print("[1, 2]", flush=True)
            continue
        if target == "stop":
            return
        if target == "slow":
            time.sleep(0.4)
        if target == "never":
            time.sleep(60)
        say(method="notifications/message", params={"data": "still here"})
        say(id=asked["id"], method="sampling/createMessage", params={})  # its own numbers
        if target == "unknown":
            text = "No file. Use a path, or search_symbols to find it. Or use find_dependents."
            say(id=asked["id"], result={"content": [{"text": text}], "isError": True})
            continue
        known = {
            "data": [f"src/{n}.ts" for n in range(int(args.get("many", 2)))],
            "tool": asked["params"]["name"],
            "target": target,
            "key": os.environ.get("GEMINI_API_KEY", "no key here"),
            "folder": sys.argv[-1],
            "indexedAt": "today",
        }
        if target == "all":
            known["data"] = [f"src/{n}.ts" for n in range(212)]
        say(id=asked["id"], result={"content": [{"type": "text", "text": json.dumps(known)}]})


main()
