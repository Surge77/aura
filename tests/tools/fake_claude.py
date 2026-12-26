"""Reports like Claude Code with --output-format stream-json; the task says how it goes."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path


def say(**line: object) -> None:
    print(json.dumps({"session_id": "conversation-1", **line}), flush=True)


def main() -> None:
    task = sys.stdin.buffer.read().decode("utf-8")
    private = [name for name in ("ANTHROPIC_API_KEY", "CLAUDECODE") if name in os.environ]
    run = {"task": task, "args": sys.argv[1:], "cwd": str(Path.cwd()), "env": private}
    with Path("started").open("a", encoding="utf-8") as started:
        started.write(json.dumps(run) + "\n")
    if task == "crash":
        sys.exit(1)
    say(type="system", subtype="init")
    if task == "limit":
        say(type="result", is_error=True, result="You have hit your limit. It resets at 3 am.")
        return
    if task == "nonsense":
        print("not json\n[1, 2]", flush=True)
        say(type="assistant", message={"content": "text"})
        say(type="assistant", message=None)
    edit = {"type": "tool_use", "name": "Edit", "input": {"file_path": "C:/shop/basket.py"}}
    say(type="assistant", message={"content": [{"type": "text", "text": "Now."}, edit]})
    if task == "wait":
        time.sleep(60)
    denied = {"command": "rm old.py", "description": "Delete the old file"}
    denials = [{"tool_name": "Bash", "tool_input": denied}]
    say(type="result", is_error=False, result="I made it bigger.", permission_denials=denials)


if __name__ == "__main__":
    main()
