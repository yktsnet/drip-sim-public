import subprocess
import sys
from pathlib import Path


def test_guarantee_list_matches_comments():
    root = Path(__file__).resolve().parents[1]
    done = subprocess.run(
        [sys.executable, str(root / ".claude" / "scripts" / "guarantees.py"), "list", "--check"],
        cwd=root,
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stderr
