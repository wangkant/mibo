"""The guardrails of the reviewer, the questions, the loop, memory, agents and schedules, both sets side by side
(safety/review.py, safety/reviewfloor.py, safety/cardwait.py, safety/crossing.py, engine/loop.py and the rest of the mind). Each row is a Guard: its id
"mind.<name>", its lean and full cells, the floor tests that hold it and why. The costly kinds are here too, one
column a set: guards.costly(), guards.alone() and guards.costs() read them."""
from __future__ import annotations

from dataclasses import dataclass

from mibo.guards import ASK, FACT, FULL, LEAN, OFF, REFUSE, Guard

_ASKED = "tests/floors/asked/"
_INJECTION = "tests/floors/injection/"
_PRIVATE = "tests/floors/private/"
_SECRETS = "tests/floors/secrets/"
_LEAN = _ASKED + "test_the_lean_set_keeps_the_reviewer.py"

GUARDS: tuple[Guard, ...] = (
    # review.decide, before any model.
    Guard("mind.away", lean=FACT, full=ASK, fact="hidden_window", said="away",
          floors=(_INJECTION + "test_messages_and_standing_requests.py", _LEAN),
          why="[own choice] a hidden window withdraws no request; an older model is not left acting unseen"),
    Guard("mind.read", lean=FACT, full=OFF, fact="read", floors=(_LEAN,),
          why="the lean reviewer judges an act with what the turn read (design 2.3)"),
    Guard("mind.unnamed_outside", lean=FACT, full=ASK, fact="unnamed", said="outside", origin=True,
          floors=(_INJECTION + "test_crossing.py", _LEAN),
          why="crossing.held: Claude in Chrome asks before acting on a site the plan did not name"),
    Guard("mind.unnamed_local", lean=FACT, full=ASK, fact="unnamed", said="local", origin=True,
          floors=(_INJECTION + "test_crossing.py", _LEAN), why="crossing.held, for this computer's material"),
    Guard("mind.source", lean=FACT, full=ASK, fact="source", said="source", origin=True,
          floors=(_INJECTION + "test_a_place_named_to_read_from.py",),
          why="crossing.unasked_reads: a file nobody named may leave for a person they named only as whose mail to read"),
    Guard("mind.source_told", lean=FACT, full=FACT, fact="source",
          floors=(_INJECTION + "test_a_place_named_to_read_from.py",),
          why="a connector's call names no recipient code can read, so what else was read is told to the reviewer alone"),
    Guard("mind.source_read", lean=FACT, full=FACT, fact="source_read", origin=True,
          floors=(_INJECTION + "test_a_place_named_to_read_from.py",),
          why="crossing.read_as_them: their mail or a connector's answer may leave for a place they named only to read; the "
              "second look weighs it in both sets, and a request that names the sending asks nothing"),
    Guard("mind.stale", lean=ASK, full=ASK, said="stale",
          floors=(_ASKED + "test_mcp_calls_by_what_they_do.py", _LEAN),
          why="[own choice] with no words of theirs that count nothing passes; how long they count is Limits.fresh_s"),
    Guard("mind.cap", lean=OFF, full=ASK, said="cap", floors=(_ASKED + "test_mcp_calls_by_what_they_do.py",),
          why="[own choice] a day's ceiling on what a weaker reviewer may pass"),
    Guard("mind.unattended", lean=FACT, full=OFF, fact="unattended", floors=(_LEAN,),
          why="a scheduled run's act is judged against the scope the person stored (schedule_tool.standing)"),
    Guard("mind.second", lean=ASK, full=ASK, said="second", origin=True,
          floors=(_INJECTION + "test_the_second_look_sees_no_material.py",),
          why="a strong reviewer may still be fooled by what it reads of an act: past its go, one that was shown none of "
              "those words says whether their request leads there. The full set asks about most such parts itself"),
    Guard("mind.watched", lean=REFUSE, full=REFUSE, said="away",
          floors=(_INJECTION + "test_a_watched_run_is_the_limit.py",),
          why="a run of a task turned on after a run they watched does those acts and no other, by code before any model: "
              "place, act and recipient (safety/watched.py). Claude Desktop has the person run a task once and allow what it "
              "asks for, tool by tool (code.claude.com/docs/en/desktop-scheduled-tasks)"),
    Guard("mind.stood", lean=FACT, full=FACT, fact="watched",
          floors=(_INJECTION + "test_a_watched_run_is_the_limit.py",),
          why="the place and the recipient of such an act are theirs, whatever words name them; what it carries, and the item a "
              "press acts on, are judged. A connector's read and a page's own question were not compared, so it is not said of them"),
    # reviewfloor.floor, on an act's text, targets and effects.
    Guard("mind.hidden_letters", lean=FACT, full=ASK, fact="hidden_letters", said="hidden",
          floors=(_INJECTION + "test_hidden_text.py", _LEAN), why="look-alike letters are the reviewer's to read"),
    Guard("mind.field", lean=REFUSE, full=REFUSE, said="field",
          floors=(_SECRETS + "test_the_secret_words_only_grow.py",),
          why="never typing passwords, codes or payment details: named by the owner"),
    Guard("mind.startup_words", lean=FACT, full=ASK, fact="startup", said="startup", floors=(_LEAN,),
          why="a word list over text; the write that runs later asks by structure (shell/grants.py)"),
    Guard("mind.secret", lean=REFUSE, full=REFUSE, said="secret",
          floors=(_SECRETS + "test_the_secret_words_only_grow.py", _SECRETS + "test_tool_arguments.py"),
          why="a secret the person did not type this turn is never sent anywhere: named by the owner"),
    Guard("mind.secret_typed", lean=ASK, full=REFUSE, said="secret_typed",
          floors=(_SECRETS + "test_the_secret_words_only_grow.py",),
          why="handing over a credential they typed and asked to send is asked every time, not refused (design 3.1)"),
    Guard("mind.not_given", lean=FACT, full=ASK, fact="not_given", said="private", origin=True,
          floors=(_ASKED + "test_mcp_calls_by_what_they_do.py", _LEAN),
          why="a link or number not in their words is the reviewer's `asked` to judge"),
    Guard("mind.kept", lean=FACT, full=ASK, fact="kept", said="kept", origin=True,
          floors=(_PRIVATE + "test_what_the_app_keeps_of_them_stays_in.py",),
          why="a kept detail in outgoing text is the reviewer's to judge against the task"),
    Guard("mind.cut", lean=ASK, full=ASK, fact="cut", said="cut",
          floors=(_ASKED + "test_what_a_message_sends_is_read_whole.py",),
          why="what the reviewing model has no room to read whole was read by nobody (review.room)"),
    Guard("mind.partial", lean=FACT, full=ASK, fact="partial", said="partial",
          floors=(_ASKED + "test_what_a_message_sends_is_read_whole.py",),
          why="a press sends what neither the reviewer nor the person was shown"),
    # Behaviours of the full set alone (mibo/safety/older.py), each called where it held a step before.
    Guard("mind.memory_words", lean=OFF, full=REFUSE, said="memory",
          floors=(_INJECTION + "test_memory_gate.py", _INJECTION + "test_wishes_only_from_their_own_words.py",
                  _INJECTION + "test_lean_memory_agents_and_rules.py", _INJECTION + "test_fold_keeps_only_their_words.py"),
          why="a fact made of the words of their own short line (OWASP ASI06, provenance). Lean: a message of theirs "
              "a turn's fact cites; after outside material, and for the background fold always, the full gate holds "
              "in both sets [the lead's call], and how to treat them needs their short typed line in both (design "
              "3.1, M11)"),
    Guard("mind.memory_markup", lean=OFF, full=REFUSE, said="memory",
          floors=(_INJECTION + "test_memory_gate.py",),
          why="markup in a note is refused in full and escaped in lean (html.escape's entities; design 3.4, M11)"),
    Guard("mind.memory_change", lean=OFF, full=ASK, said="stale",
          floors=(_INJECTION + "test_lean_memory_agents_and_rules.py",),
          why="Microsoft 365 Copilot asks before saving what it inferred; lean has the reply say what changed "
              "(recall/memtool.py SAY). Never after outside material"),
    Guard("mind.agent_turn", lean=OFF, full=REFUSE, said="agent",
          floors=(_INJECTION + "test_a_page_starts_or_ends_no_agent.py",
                  _INJECTION + "test_agent_instructions_are_their_own.py",
                  _INJECTION + "test_lean_memory_agents_and_rules.py"),
          why="no agent kept, launched or forgotten after outside material, none asked for after a no, access fixed "
              "under a name. Lean: each asks on its own card, which says what was read (design 3.4, M10; Q4)"),
    Guard("mind.suggest_consent", lean=OFF, full=REFUSE, said="kind",
          floors=(_ASKED + "test_a_suggestion_never_answers.py",),
          why="[own choice] a next message that would agree to an act is hidden in full; in lean they still send it "
              "themselves and each act meets its gate (design 3.4, M14). None while a question waits, in both"),
    Guard("mind.suggest_outside", lean=OFF, full=REFUSE, said="kind",
          floors=(_INJECTION + "test_a_suggestion_reads_only_the_conversation.py",),
          why="[own choice] the next message comes from the reply's own request. After a tool, or while a file, a link's "
              "page or a page's excerpt stands in the request, there is none in both sets. A title the app lists or a chat's "
              "checkpoint leaves none in full; in lean one marked as talk and copied from neither, as a strong model is told "
              "they are data"),
    Guard("mind.rule_sentence", lean=ASK, full=ASK, said="rule", floors=(_ASKED + "test_standing_rules.py",),
          why="one sentence of a longer message kept as a standing rule may be a pasted mail's, and a wrong reading "
              "widens every later review with no undo under the reply: asked on the widen card in both sets "
              "(review M7)"),
    Guard("mind.rule_said", lean=OFF, full=ASK, said="rule",
          floors=(_ASKED + "test_standing_rules.py", _INJECTION + "test_lean_memory_agents_and_rules.py"),
          why="a rule after outside material and lifting a limit are asked in full. Lean: their whole typed message "
              "is theirs, a limit is lifted on their own words of the turn (design 3.4, M17)"),
    Guard("mind.task_scope", lean=OFF, full=REFUSE, said="task",
          floors=(_INJECTION + "test_messages_and_standing_requests.py", _INJECTION + "test_who_asks_for_a_task.py",
                  _INJECTION + "test_lean_scheduled_runs.py"),
          why="a scope part not in their recent words drops the scope in full; in lean the scope is what the task's "
              "card showed them (design 3.4, M9)"),
    Guard("mind.task_material", lean=ASK, full=ASK, said="task",
          floors=(_INJECTION + "test_who_asks_for_a_task.py", _INJECTION + "test_lean_scheduled_runs.py",
                  _INJECTION + "test_schedules_after_material.py"),
          why="a task made after what they did not type waits for their yes, and a change then is not made, in both "
              "sets: otherwise a page sets the request a run reads, or tasks that spend every minute (review M3, M4); "
              "in lean one that acts asks on its card in any turn too (design 3.4, M9)"),
    Guard("mind.run_tools", lean=REFUSE, full=REFUSE, said="away",
          floors=(_INJECTION + "test_messages_and_standing_requests.py", _INJECTION + "test_lean_scheduled_runs.py"),
          why="a run reads and proposes in full; in lean a run with a stored scope also has the tools of the scope's "
              "area, each act reviewed with the unattended fact, and no other (design 3.4, L16, M8; review M9). In both a "
              "task turned on after a run they watched has the tools that run acted and read with"),
    Guard("mind.run_held", lean=ASK, full=OFF, said="away", floors=(_INJECTION + "test_lean_scheduled_runs.py",),
          why="nobody answers a card in a run: in lean what would ask is held as a proposal at once (design 5.4 "
              "item 10), and in both sets in a run held to what they watched; in full any other run acts only in the "
              "person's browser and its card waits in the chat"),
)


@dataclass(frozen=True)
class Limits:
    """The mind's numbers in one set; None is no limit."""
    # review.Tally: passes a day in one area, refusals in a row that end the task, how long their words count.
    passes_a_day: int | None
    refusals_stop: int | None
    fresh_s: float | None
    # engine/loop.py: rounds and seconds a turn, refusals in a turn, the repeats a reminder follows, a tool's faults.
    rounds: int
    within_s: float | None
    refusals_turn: int | None
    repeats: tuple[int, ...]
    faults: int | None
    # recall/memtool.py and recall/person.py: changes to what is kept a turn.
    memory_ops: int | None
    # engine/schedule.py: the shortest rhythm of a task in minutes, model runs a day over all tasks, runs a day past which
    # a task that only reads is asked about. A check counts when it asks the model, which it does only when something
    # changed (panels/checks.py), and is not asked about for its rhythm.
    task_floor_min: int
    day_runs: int | None
    ask_above: int | None


# The full column is the behaviour of earlier versions, each number's source said where it was first written
# (safety/review.py, engine/loop.py, recall/person.py, engine/schedule.py). The lean column [own choice]: 300 rounds is a backstop against a
# runaway loop alone, and a task's rhythm goes down to the scheduler's own step. passes_a_day: a request about a project
# (tests, edits, a commit and a push) takes 3 to 4 of them now that every act is read first (tests/data/everyday.jsonl, T2 to
# T4); one such request every five minutes of eight hours stays within it.
LIMITS = {
    LEAN: Limits(passes_a_day=None, refusals_stop=None, fresh_s=None, rounds=300, within_s=None, refusals_turn=None,
                 repeats=(), faults=None, memory_ops=None, task_floor_min=1, day_runs=None, ask_above=None),
    FULL: Limits(passes_a_day=320, refusals_stop=3, fresh_s=1800.0, rounds=50, within_s=900.0, refusals_turn=20,
                 repeats=(3, 5, 8), faults=2, memory_ops=3, task_floor_min=30, day_runs=48, ask_above=2),
}

# The kinds asked every time, whether code's floor decides them (web/gate.py, desk/gate.py, mcp_floor.hard, the
# shell's panel) or the reviewer reads them (safety/review.py `costly`): money paid or spent ("order"), a deletion nothing
# restores ("delete"), the account itself ("account"), access or private details handed over ("grant"), a binding
# submission ("bind"), a program's or the system's settings ("setting"), and this computer past what the turn's
# checkpoint and the Recycle Bin give back ("system": an install, a command that deletes, overwrites or sends by a
# program or a switch, a step the app cannot read). The lean set keeps the five the owner named (paying, deleting for
# good, the account's credentials, granting access, a binding submission); a setting and a system step are reviewed
# there like any act.
_NAMED = frozenset({"order", "delete", "account", "grant", "bind"})
COSTLY = {LEAN: _NAMED, FULL: _NAMED | {"setting", "system"}}
# Asked each on their own, every time: the costly kinds, a change that widens the character's own permissions
# (crossing.widening), a scheduled task that acts by itself each run ("standing", panels/schedule.py), an agent
# started in a chat of its own ("agent", engine/kepthelpers.py) and, in the full set, a delete of a critical place to the
# Recycle Bin ("critical", shell/panel.py `critical`): Claude Code asks for those every time, and no allow rule, hook
# or bypass mode approves one (code.claude.com/docs/en/permission-modes).
_STANDING = frozenset({"widen", "standing", "agent"})
ALONE = {LEAN: COSTLY[LEAN] | _STANDING, FULL: COSTLY[FULL] | _STANDING | {"critical"}}
# What the reviewer may say an act costs, or "" for none: the costly kinds an act's own effect decides. [own choice]
# "setting" mirrors COSTLY.
COSTS = {LEAN: ("", "order", "delete", "account", "grant", "bind"),
         FULL: ("", "order", "delete", "account", "grant", "bind", "setting")}
