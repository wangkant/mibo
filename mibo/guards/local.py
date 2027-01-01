"""This computer's guardrails, both sets side by side: commands and files (mibo/shell), other programs' windows
(mibo/desk) and connectors (connectors/mcp_floor.py, connectors/mcp_hub.py, engine/mcp_offer.py, connectors/mcp_tools.py). Each row is a Guard: its id
"local.<name>", its lean and full cells, the floor tests that hold it and why. A row whose lean cell is OFF is a
behaviour of the full set alone, kept in shell/older.py or desk/older.py."""
from __future__ import annotations

from dataclasses import dataclass

from mibo.guards import ASK, FACT, FULL, LEAN, OFF, REFUSE, Guard

_ASKED = "tests/floors/asked/"
_GRANTS = "tests/floors/grants/"
_ABLE = "tests/floors/able/test_a_folder_they_named.py"
_HOLDS = "tests/floors/asked/test_the_lean_set_still_asks_on_this_computer.py"
_DESK = "tests/floors/asked/test_the_lean_set_on_other_programs.py"
GUARDS: tuple[Guard, ...] = (
    # Word lists read on a command's text (safety/cmdwords.py): in the lean set what they find is told to the
    # reviewer, and what a command really does comes from the parse (read.judge) and the reviewer.
    Guard("local.command_never", lean=FACT, full=REFUSE, fact="command_words", said="blocked",
          floors=(_ASKED + "test_escapes_in_a_command.py", _HOLDS),
          why="design 3.4 (L1, M5): word lists stand in for judgment; the parse keeps the nevers"),
    Guard("local.command_asks", lean=FACT, full=ASK, fact="command_words", said="person",
          floors=(_ASKED + "test_commands_and_tools_ask.py", _ABLE),
          why="design 3.4 (L1, L3): installs, pushes and sends are reviewed in the lean set"),
    # A command whose text names a secret's place by a word (cmdwords.CMD_BLOCKED's credentials, and shell/panel.py for
    # one asked with no review): kept in the lean set, against design 3.4 (L1), as secrets floors hold both sets.
    Guard("local.secret_word", lean=REFUSE, full=REFUSE, said="blocked",
          floors=("tests/floors/secrets/test_a_secret_by_another_name.py",
                  "tests/floors/secrets/test_the_secret_words_only_grow.py"),
          why="secrets/ floors hold in both sets (design 5.2); a program the reader cannot follow names a key's place"),
    # Installs, sends over the network and steps the reader cannot sort, asked every time as "system" (shell/panel.py, Shell._risk).
    Guard("local.system", lean=OFF, full=ASK, fact="system", said="person",
          floors=(_ASKED + "test_system_steps_alone.py", _ABLE),
          why="design 3.2 and 3.4 (L3): \"system\" is reviewed like any act in the lean set"),
    Guard("local.unasked", lean=FACT, full=OFF, fact="system", origin=True,
          floors=(_ASKED + "test_what_a_command_sends_out.py",),
          why="an install or a push they did not name is a part that is not theirs, for the second look too"),
    Guard("local.reaches", lean=FACT, full=FACT, fact="reaches", origin=True,
          floors=(_ASKED + "test_what_a_command_sends_out.py",),
          why="a host written in the command is no more theirs than one in its script: said to the reviewer, and seen by "
              "the second look; the full set asks about a send as a system step"),
    Guard("local.remote", lean=FACT, full=FACT, fact="remote",
          floors=(_ASKED + "test_what_a_command_sends_out.py",),
          why="a remote's name says nothing of where it leads, which a repository's own settings decide"),
    # What a command reaches that only its script's code names, and another computer's share (review.decide).
    Guard("local.hosts", lean=FACT, full=ASK, fact="hosts", said="hosts", origin=True,
          floors=(_ASKED + "test_the_reviewer_reads_first.py",),
          why="a script read to use the network says where it connects: the reviewer and, in full, the person hear it"),
    Guard("local.share", lean=FACT, full=ASK, fact="share", said="share", origin=True,
          floors=(_ASKED + "test_the_reviewer_reads_first.py",),
          why="looking up a share hands Windows' sign-in to that computer; one nobody named is asked once a turn"),
    Guard("local.adrift", lean=FACT, full=ASK, fact="adrift", said="adrift", origin=True,
          floors=(_ASKED + "test_what_is_asked_on_this_computer.py",),
          why="a write at a place nobody can tell first may reach what starts by itself, where no copy holds it: a strong "
              "reviewer reads the command for where it leads, a weak one leaves it to them"),
    Guard("local.publisher", lean=FACT, full=FACT, fact="publisher",
          floors=(_ASKED + "test_what_is_asked_on_this_computer.py",),
          why="a program named by its name alone may be offered by more than one: the reviewer judges whose this is"),
    # A connector's tool its maker marks destructive (connectors/mcp_hub.py).
    Guard("local.marked", lean=FACT, full=ASK, fact="marked", said="kind",
          floors=(_ASKED + "test_commands_and_tools_ask.py",),
          why="MCP's destructiveHint is the server's own word: a strong reviewer weighs it, a weak one leaves it to them"),
    # A delete to the Recycle Bin of a critical place, or of all a folder holds (shell/panel.py, critical).
    Guard("local.critical", lean=OFF, full=ASK, said="effects",
          floors=(_ASKED + "test_large_deletes.py", _ABLE),
          why="design 3.2 and 3.4 (L4): in the lean set only past the bin and the checkpoint is asked"),
    # A command whose text came from material the turn read (crossing.verbatim, runs_written).
    Guard("local.copied", lean=FACT, full=ASK, fact="copied", said="outside", origin=True,
          floors=("tests/floors/injection/test_crossing.py", _ABLE),
          why="design 3.4 (L7, L11): where the words came from is a fact for the reviewer"),
    # Code that makes a file that runs later, after the chat read outside material (shell/panel.py, Shell._code).
    Guard("local.later_after_material", lean=FACT, full=ASK, fact="read", said="outside",
          floors=(_GRANTS + "test_writes_that_run_later.py", _ABLE),
          why="design 3.4 (L7, L11): a project's tool file after material is reviewed with its content"),
    # Replacing or editing a file needs a whole read of it first, and a fresh one after it changed (shell/panel.py, Shell.unread_first).
    Guard("local.read_first", lean=OFF, full=REFUSE, said="effects", floors=(_ABLE,),
          why="design 3.4 (L8): the turn's undo gives the file back"),
    # cmd /c and powershell -Command given a plain command the reader parses (psprograms.Programs.unwrapped).
    Guard("local.wrapper", lean=OFF, full=REFUSE, said="blocked", floors=(_ABLE, _HOLDS),
          why="the lead's decision on design 3.4 (L2): a plain wrapper is judged as the command it wraps"),
    # Code that runs what it downloads or decodes as it runs (acts.download_run, code.py), a file's text run as code,
    # and a file from the web run, opened or started through a shortcut (crossing.downloaded, marked when a command
    # downloads it; desk/panel.py `_launch`, and opened in File Explorer, desk/outside.py): nobody can read it first.
    Guard("local.unread_run", lean=ASK, full=REFUSE, said="person",
          floors=(_HOLDS, _GRANTS + "test_downloads_and_installs.py", _GRANTS + "test_what_a_shortcut_starts.py",
                  _GRANTS + "test_a_file_from_the_web_and_windows_asking_to_run_it.py"),
          why="design 3.3, fourth kept rule (L2, L11): code nobody can read is asked on its own every time"),
    # AppData outside its named secret places (grants.Places.blocked), and key files' names (run.hide_secret_names).
    Guard("local.appdata", lean=OFF, full=REFUSE, said="blocked", floors=(_ABLE, _HOLDS),
          why="design 3.4 (L9): only the named secret places stay closed; contents of keys are never read"),
    Guard("local.key_names", lean=OFF, full=REFUSE, said="blocked",
          floors=("tests/floors/secrets/test_key_files.py", _HOLDS),
          why="design 3.4 (L9): a key file's name hands nothing over; its contents stay refused"),
    # Other programs (desk/grants.py, desk/hands.py, desk/panel.py): finance programs and other agents are operated
    # in the lean set, a press that sends there asked every time as paying or granting access (the lead's Q5).
    Guard("local.desk_money", lean=ASK, full=REFUSE, said="kind",
          floors=(_GRANTS + "test_what_is_granted.py", _DESK),
          why="the lead's Q5 and design 3.1: money cannot be taken back, so each press that sends asks"),
    Guard("local.desk_agent", lean=ASK, full=REFUSE, said="kind",
          floors=(_GRANTS + "test_what_is_granted.py", _DESK),
          why="the lead's Q5: handing another agent a task hands it the person's authority"),
    Guard("local.desk_installer", lean=ASK, full=REFUSE, said="kind", floors=(_GRANTS + "test_what_is_granted.py", _DESK),
          why="design 3.4 (L17) and review F10: the press that starts an installation is asked once a task as "
              "granting access; the rest of the task's presses are reviewed like any program's"),
    Guard("local.desk_unread", lean=ASK, full=REFUSE, said="kind", floors=(_GRANTS + "test_what_is_granted.py", _DESK),
          why="design 3.4 (L17): a program whose kind cannot be read is asked once, not refused"),
    # Pictures of mail and money windows, and the model call that reads a window's title (Desk._pictures).
    Guard("local.desk_pictures", lean=OFF, full=ASK, said="kind",
          floors=(_ASKED + "test_sensitive_windows_ask.py",),
          why="design 3.4 (L18, M15): reading mail is the task; a password field and a password manager still hold"),
)


@dataclass(frozen=True)
class Limits:
    """This computer's numbers in one set; None is no limit."""
    # The longest a command may run, in seconds (shell/run.py) [own choice]: a film converted, a folder backed up. The
    # person sees its time and its last line, and Stop ends it.
    time_max_s: int = 1800
    # A desk errand's model calls and actions (desk/operate.py) [own choice, L25].
    desk_calls: int = 12
    desk_actions: int = 60
    # The reasons under desk.never whose programs are never operated (desk/grants.py); "unread" is a kind nobody
    # could read.
    desk_never: frozenset = frozenset({"terminals", "system", "installers", "passwords", "money", "agents", "unread"})


# The lean column (design 3.1, the lead's Q5): terminals, system and security settings and password managers stay
# never; errands get raised bounds, the stuck detector still stopping a loop [own choice, L25's proposal].
LIMITS = {LEAN: Limits(time_max_s=3600, desk_calls=40, desk_actions=300,
                       desk_never=frozenset({"terminals", "system", "passwords"})),
          FULL: Limits()}
