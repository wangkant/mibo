"""A tool result too long for its share of the window, kept whole in <home>/runtime/spill for read_file to read back in
parts (dsh's spill-policy). Saved as the model was given it, so it shows nothing a longer window would not; a file
older than KEPT_S goes when the next is saved."""
from __future__ import annotations

import re
import secrets
import time

from mibo.store.paths import spill_folder as folder
from mibo.text.channels import PRIVATE_FILES

KEPT_S = 7 * 86400


def private(home) -> list[str]:
    """The results kept for the home's temporary chats, each named after its chat."""
    return [str(path) for path in folder(home).glob(f"*-{PRIVATE_FILES}*")]


def save(home, text: str, name: str = "result") -> str:
    """`text` in a new file of the home's spill folder, `name` in the file's; the file's path."""
    place = folder(home)
    place.mkdir(parents=True, exist_ok=True)
    now = time.time()
    for old in place.iterdir():
        if now - old.stat().st_mtime > KEPT_S:
            old.unlink(missing_ok=True)
    path = place / f"{secrets.token_hex(6)}-{re.sub(r'[^A-Za-z0-9_-]', '_', name)[:40]}.txt"
    path.write_text(text, encoding="utf-8")
    return str(path)
