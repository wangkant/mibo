"""Doing things on this computer by command, for the person, behind permissions kept in code.

A command is read with PowerShell's own parser, held against the grants, then run, asked about or refused; the words
the person sees are the app's, never the model's. The fresh `-NoProfile -NonInteractive` PowerShell per command,
pinned UTF-8, capped output and whole-tree end follow DeepSeek's dsh (MIT, see NOTICE)."""
