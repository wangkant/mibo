"""Commands' and files' behaviours of the full set alone, reached through guards.older("shell"): in the lean set each
hook returns None at the same point. Each marks the tool record when it holds a step (guards/local.py names it)."""
from __future__ import annotations

from mibo import guards
from mibo.safety.cmdwords import costly_command


class Older:
    """One method a behaviour."""

    def system(self, verdict, command: str, job: dict | None) -> str | None:
        """"system", asked every time, for an install, a send over the network, a step the reader cannot sort, or a
        command whose program or switches delete, overwrite or send (cmdwords.costly_command)."""
        from mibo.shell.panel import GRANTS_LATER, system_act  # noqa: PLC0415 start
        if any(system_act(a) or (a.kind == "unknown" and a.what in GRANTS_LATER) for a in verdict.reasons) or (
                not job and costly_command(command)):
            guards.mark("local.system", "asked")
            return "system"
        return None

    def emptied(self, empties: bool) -> bool | None:
        """A delete to the Recycle Bin of all a folder holds is critical (panel.critical)."""
        if empties:
            guards.mark("local.critical", "asked")
            return True
        return None

    def unread(self, shell, job: dict, args: dict, conversation: str) -> tuple[str, bool] | None:
        """Why a write over or an edit of an existing file is not done before a whole, fresh read of it (panel's)."""
        why, stale = shell.unread_first(job, args, conversation)
        if why:
            guards.mark("local.read_first", "refused")
        return why, stale

    def drive_closed(self, path: str) -> bool | None:
        """A place on Windows' own drive outside the profile is not open by default: a command asks for its folder
        first (Grants._by_default)."""
        return True

    def wrapper(self) -> bool | None:
        """A plain `cmd /c` or `powershell -Command` stays hidden, refused, though the reader could follow it
        (psprograms.wrapped)."""
        guards.mark("local.wrapper", "refused")
        return True

    def unread_run(self) -> bool | None:
        """Code that runs what it downloads or decodes as it runs is never run (acts.never)."""
        guards.mark("local.unread_run", "refused")
        return True

    def appdata(self) -> bool | None:
        """All of AppData is other programs' data, not read (grants.Places.blocked). Unmarked: it is asked once a
        path, many times a listing."""
        return True

    def key_names(self) -> bool | None:
        """A key file's name is left out of a listing and hidden in what a command prints (files.listing,
        run.hide_secret_names). Unmarked, as `appdata`."""
        return True
