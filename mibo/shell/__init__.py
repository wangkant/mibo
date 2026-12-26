"""Doing things on this computer by command, for the person, behind permissions kept in code.

A command is read before it runs, with PowerShell's own parser on Windows and as bash on macOS and Linux (bashfree.py,
bashread.py), held against the grants, then run, asked about or refused; the words the person sees are the app's, never
the model's. The fresh `-NoProfile -NonInteractive` PowerShell per command, pinned UTF-8, capped output and whole-tree
end follow DeepSeek's dsh (MIT, see NOTICE)."""
