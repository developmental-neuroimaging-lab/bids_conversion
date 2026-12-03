"""Shared checks for required macOS-mounted network volumes."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from collections.abc import Iterable


def report_unavailable_volumes(required_volumes: Iterable[Path]) -> bool:
    """Report unmounted volumes and return True if any are unavailable."""
    unavailable = [
        volume
        for volume in required_volumes
        if not volume.is_dir() or not os.path.ismount(volume)
    ]
    if not unavailable:
        return False

    volume_list = ", ".join(str(volume) for volume in unavailable)
    print(
        "Required mounted volume(s) are not addressable: "
        f"{volume_list}. Check server connections, mount these volumes, "
        "and run the script again.",
        file=sys.stderr,
    )
    return True
