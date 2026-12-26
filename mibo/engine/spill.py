"""A tool result too long for its share of the window, kept whole in <home>/runtime/spill for read_file to read back in
parts (dsh's spill-policy). Saved as the model was given it, so it shows nothing a longer window would not; a file
older than KEPT_S goes when the next is saved."""
from __future__ import annotations

import contextlib
import logging
import re
import secrets
import time

from mibo.store.paths import spill_folder as folder
from mibo.text.channels import PRIVATE_FILES

logger = logging.getLogger("agent")

KEPT_S = 7 * 86400


def private(home) -> list[str]:
    """The results kept for the home's temporary chats, each named after its chat."""
    return [str(path) for path in folder(home).glob(f"*-{PRIVATE_FILES}*")]


def save(home, text: str, name: str = "result") -> str:
    """`text` in a new file of the home's spill folder, `name` in the file's; the file's path, "" where it could not be
    kept (a full disk): the turn goes on with the result's two ends (context.Fit)."""
    place = folder(home)
    path = place / f"{secrets.token_hex(6)}-{re.sub(r'[^A-Za-z0-9_-]', '_', name)[:40]}.txt"
    now = time.time()
    try:
        place.mkdir(parents=True, exist_ok=True)
        for old in place.iterdir():
            if now - old.stat().st_mtime > KEPT_S:
                # One another program holds open goes the next time.
                with contextlib.suppress(PermissionError):
                    old.unlink(missing_ok=True)
        path.write_text(text, encoding="utf-8")
    except OSError as e:
        logger.warning("[Agent] a long result is not kept whole: %s", e)
        path.unlink(missing_ok=True)
        return ""
    return str(path)
