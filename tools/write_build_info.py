"""Write the build stamp consumed by the About dialog."""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

UNKNOWN = "unknown"


def _git(root: Path, *args: str) -> str:
    try:
        result = subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True, text=True, timeout=10, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return UNKNOWN
    if result.returncode != 0:
        return UNKNOWN
    return result.stdout.strip() or UNKNOWN


def _timestamp() -> str:
    explicit = os.environ.get("JUNO_BUILD_TIMESTAMP")
    if explicit:
        return explicit
    epoch = os.environ.get("SOURCE_DATE_EPOCH")
    if epoch:
        try:
            return datetime.fromtimestamp(int(epoch), timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            pass
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def main(root: Path) -> int:
    commit = _git(root, "rev-parse", "--short=7", "HEAD")
    target = root / "juno" / "_build_info.py"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        '"""Generated build stamp. Run tools/write_build_info.py to refresh."""\n'
        f"BUILD_COMMIT = {commit!r}\n"
        f"BUILD_TIMESTAMP = {_timestamp()!r}\n",
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    root = (Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else
            Path(__file__).resolve().parent.parent)
    raise SystemExit(main(root))
