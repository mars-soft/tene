from __future__ import annotations

import pathlib
import subprocess

from .config import Config, load_config

__version__ = "0.3.0"


def _resolve_build_commit() -> str:
    pkg_dir = pathlib.Path(__file__).resolve().parent
    stamp = pkg_dir / "BUILD_COMMIT"
    if stamp.is_file():
        val = stamp.read_text(encoding="utf-8", errors="replace").strip()
        if val:
            return val
    try:
        res = subprocess.run(
            ["git", "-C", str(pkg_dir.parent), "rev-parse", "--short", "HEAD"],
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=2,
        )
        if res.returncode == 0:
            return res.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    return ""


__commit__ = _resolve_build_commit()
__build__ = __commit__ or f"v{__version__}"

__all__ = ["Config", "load_config", "__version__", "__commit__", "__build__"]
