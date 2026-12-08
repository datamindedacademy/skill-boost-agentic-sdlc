import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

GUARD = Path(__file__).resolve().parent.parent / ".claude" / "hooks" / "guard.py"


def guard_exit(root: Path, event: dict, cwd: str = "") -> int:
    """Feed one tool call to the guard as JSON on stdin, as the harness does; 2 means blocked."""
    return subprocess.run([sys.executable, str(GUARD)], input=json.dumps({**event, "cwd": cwd or str(root)}),
                          text=True, capture_output=True, env={**os.environ, "CLAUDE_PROJECT_DIR": str(root)}).returncode
