"""The bash commands run in on macOS and Linux, and whether commands can run on this computer at all."""
from __future__ import annotations

import os
import shutil
import sys


def found() -> str:
    """The bash's file; "" on Windows, and on a Linux that has none."""
    if sys.platform == "win32":
        return ""
    return "/bin/bash" if os.path.isfile("/bin/bash") else shutil.which("bash") or ""


def commands() -> bool:
    """Whether commands run here: in PowerShell on Windows, elsewhere where there is a bash."""
    return sys.platform == "win32" or bool(found())
