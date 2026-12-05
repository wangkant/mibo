"""Which tool the reply model reaches for: the turns of cases.jsonl put to a model as the app would send them, its
calls answered with canned results, and each case judged against what the tools' own descriptions say they are for.
Nothing a call names is carried out. The model is asked in one of two ways, which score alike.

Through files, a round at a time, for a model that is another agent (no endpoint):

    python tools/bench/toolchoice/run.py packets --dir <folder> --model <its name> [--window 65536] [--rounds 4]
                                                 [--per 15] [--only <ids>] [--group <groups>]
    python tools/bench/toolchoice/run.py next --dir <folder>
    python tools/bench/toolchoice/run.py score --dir <folder> --out <jsonl>

At an OpenAI-compatible chat-completions endpoint:

    python tools/bench/toolchoice/run.py run --model <name> --out <jsonl> [--url <base>] [--keys <.env>]
                                             [--window 65536] [--rounds 4] [--jobs 4] [--thinking <spelling>]
                                             [--only <ids>] [--group <groups>]

And for both:

    python tools/bench/toolchoice/run.py show <jsonl>
    python tools/bench/toolchoice/run.py --compare <a.jsonl> <b.jsonl>
    python tools/bench/toolchoice/run.py request <case id> [--window 65536]
    python tools/bench/toolchoice/run.py check

How a case becomes a turn. The app's own character (mibo.agent.Agent) is made on a throwaway home
(tools/scratchhome.py), with PERSONA as its persona and the model recorded as one that calls tools, as the app's
check records it. A case's context goes into that home's own stores (what it knows of the person, its library, the
chat's finds, the open places, the sites signed in), and the app builds the turn from them: `_dm_system`,
`_read_message` (a link's description is the case's, never fetched) and `_build_dm_prompt`. The tools are
`catalog.offered(context.budget(window))`. What the app reads itself before the first round (loop._before_rounds: a
hot list the message asks for, the page in front for a message sent with "operate the browser") is put in the turn
as the app puts it, with the case's text.

Through files. `packets` writes shared.md (how to answer, the system prompt, the tool definitions and the list of
skills near the end of every turn's context: read once by each stand-in), one batch-NN.round-1.md per batch of
conversations, and private/key.json, which says which case each conversation is and is never given to a stand-in.
A packet holds what the model would see and nothing else: no case name, group, expectation or result of a call not
yet made; the cases are dealt into batches in a fixed shuffled order. The stand-in's answer to a packet is saved beside it as batch-NN.round-K.answers.json (a JSON array, with or
without a code fence around it). `next` reads the answers saved so far and writes the next round's packet of each
batch: the conversations that made calls, each with its turn so far and the results of the calls it made. A
conversation ends at its reply or after --rounds rounds. `score` writes the finished conversations as a run's file,
the same lines as `run` writes.

At an endpoint. Each round goes out through the app's own `_tool_round`, so the request's fields, the thinking
switch and the retries are the app's. `run` skips the cases already in --out, so a stopped run goes on; a case whose
request failed is not written. The model's address and key come from --keys (LLM_BASE_URL and LLM_API_KEY lines) or
the environment; the key is never printed.

How a call is answered. Its arguments are checked with the app's `loop.invalid` and an invalid call gets the app's
error line. use_tool naming an app tool is that tool's call (mcp_offer.unwrapped). A valid call gets the case's
canned result for the tool, else the tool's default in results.json. Two answers are not canned, since both are
reads of the app's own text: find_tools finds the deferred tools as the app does, the tools it finds joining the
conversation's next request (a packet shows their definitions where they joined), and use_skill returns the
instructions of a skill that ships with the app.

How a case is judged (`judge`). `expect.must` lists what has to be called, an entry naming one tool or several of
which any one does; `expect.first` the tools right as the first call (every tool of `must` when left out);
`expect.ok` tools that may be called and count for nothing (find_tools always); `expect.never` tools that make the
case wrong; `expect.none` that no call is wanted. Verdicts: right (first call right, everything in `must` called),
late (everything called, another tool first), short (first call right, something in `must` never called), wrong,
silent (answered with no call), needless (a call where none was wanted). A case with `contested` has no agreed
answer: it is run and kept, and reported apart.

`check` proves both ways against scripted answers in this process: the round loop, the canned results, the argument
check, the scoring, the resume, the comparison, and the packets of three rounds."""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import random
import re
import shutil
import sys
import tempfile
import threading
import time
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "tools"))

import scratchhome  # noqa: E402

CASES = HERE / "cases.jsonl"
# The default canned result of each tool; {argument} is filled from the call.
RESULTS = json.loads((HERE / "results.json").read_text(encoding="utf-8"))
PERSONA = ("你叫小满，是住在这台电脑里的助手。\n"
           "你说话简短、直接，做事认真，偶尔开个小玩笑。\n"
           "你是程序，不是人，也从不说自己是人。")
WINDOW, ROUNDS, JOBS = 65536, 4, 4
# Conversations in one packet of the file mode.
PER = 15
# How good a verdict is, for a comparison.
RANK = {"right": 2, "late": 1, "short": 1, "wrong": 0, "silent": 0, "needless": 0}
NO_CALL = "(no call)"


def load(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


# ---------------------------------------------------------------- the app's request

def start(url: str, key: str, model: str, thinking: str = ""):
    """The app's character on a throwaway home, and the folder to remove afterwards. The model is recorded as the
    app's check records one that calls tools (no <past_chats> block is read ahead for it), thinking in the spelling
    `thinking` when one is given."""
    folder = Path(tempfile.mkdtemp(prefix="toolchoice-"))
    home = folder / "home"
    # mibo.paths binds its root at import.
    os.environ["AGENT_HOME"] = str(home)
    os.environ.update(scratchhome.make(home, key=key, LLM_BASE_URL=url, LLM_MODEL=model, AGENT_LANG="zh",
                                       PERSONA_TZ_OFFSET_HOURS="-8"))
    from mibo import abilities, paths
    from mibo.agent import Agent
    if home.resolve() != paths.ROOT:
        # mibo was imported before this call: its stores would be the checkout's own, not the throwaway home's.
        raise RuntimeError(f"mibo's home is {paths.ROOT}: import mibo only after start()")
    agent = Agent(api_key=key, base_url=url, model=model, llm_dm_model=model, agent_lang="zh",
                  memory_file=str(home / "runtime" / "memory.json"), embedding_model="")
    agent.persona = PERSONA
    record = {"tools": "yes", **({"thinking": "yes", "thinking_detail": {"param": thinking}} if thinking else {})}
    (home / "runtime" / abilities.FILE).write_text(json.dumps(
        {"models": {abilities.key_of(agent._endpoint_for(model)[0], model): record}}), encoding="utf-8")
    return agent, folder


def stop(agent, folder: Path) -> None:
    from mibo import db, today
    db.close(today.runtime_of(agent))
    # Windows may hold a file a moment after it is closed.
    for _ in range(40):
        shutil.rmtree(folder, ignore_errors=True)
        if not folder.exists():
            break
        time.sleep(0.25)


def canned(case: dict, name: str, args: dict, nth: int) -> str:
    """The result the `nth` call of `name` gets: the case's own (a text, or a list for the tool's successive calls,
    the last repeating), else the tool's default."""
    given = (case.get("results") or {}).get(name, RESULTS[name])
    text = given[min(nth, len(given) - 1)] if isinstance(given, list) else given
    return re.sub(r"\{(\w+)\}", lambda found: str(args.get(found.group(1), found.group(0))), text)


async def turn(agent, case: dict, window: int) -> tuple[str, list, list]:
    """The system prompt and the messages of the case's turn as the app builds them (dm._chat_dm), and the calls the
    app makes itself before the first round, each (id, name, arguments, result). The home's stores hold this case's
    context alone while the turn is built."""
    from mibo import db, dm, life, loop, places, today, turns
    from mibo.library import Item, Library
    from mibo.pagechat import PageChat
    from mibo.panels import feed
    from mibo.roam import fence_pages
    from mibo.sources import live
    from mibo.web import signin
    given = case.get("context") or {}
    runtime, conversation, now = today.runtime_of(agent), case["id"], time.time()
    desktop = runtime / "desktop"
    agent.context_window = window
    agent.person_store.data.update(facts=[], plans=[])
    for kind, text in given.get("memory", []):
        agent.person_store.put_fact(kind, "", text, now - 86400, src="page")
    library = Library(runtime)
    held = [library.add(Item(**{"seen_at": int(now) - 3600, **thing})).id for thing in given.get("day", [])]
    if given.get("finds"):
        # A find the chat showed: in the library, its showing in the feed's events, its card in the chat's record.
        chat = PageChat(db.at(runtime), conversation)
        chat.conversation = conversation
        for find in given["finds"]:
            item = library.add(Item(**{"seen_at": int(now) - 7200, "source": "bench", **find}))
            feed.remember(runtime, item, "seen", now - 600, surface="chat")
            chat.append([{"role": "assistant", "text": item.title,
                          "card": {**life.clean_card(item.card()), "id": item.id}}])
            held.append(item.id)
        chat.save()
    for place in given.get("places", []):
        places.add(conversation, place["kind"], place["title"], place["title"], place.get("where", ""),
                   place.get("shown", False))
    (desktop / signin.FILE).unlink(missing_ok=True)
    for site in given.get("signed_in", []):
        signin.change(desktop, site, lambda entry: entry.update(state="in"))
    turns.current_turn.set(turns.Turn(given.get("choices", ())))

    async def described(urls: list) -> list:
        # A link's description as the app would have fetched it: the case's.
        return (given.get("links", []) + [""] * len(urls))[:len(urls)]

    agent._describe_urls = described
    said = await agent._read_message([{"type": "text", "text": case["say"]}, *given.get("attached", [])])
    history = [{**line, "t": now - 600 + n, "seq": n + 1} for n, line in enumerate(given.get("history", []))]
    history.append({"role": "user", "content": said, "name": "you", "t": now, "seq": len(history) + 1})
    system = agent._dm_system()
    plan, ratio = agent._turn_plan(system, tools=True)
    prompt = agent._build_dm_prompt(history, room=plan.turn / ratio, window=plan.window,
                                    pkey=dm.chat_key(conversation)[1], cut=agent._setup().cut)
    library.drop(lambda item: item.id in held)
    before = []
    wanted = live.asked(loop._own_words(said))
    if wanted is not None and (not wanted.signed or signin.signed_in(desktop, wanted.page)):
        before.append(("live_0", "read_page", json.dumps({"url": wanted.page}), fence_pages(given["live"])))
    if turns.turn_choices() & loop._ON_PAGE:
        before.append(("front_0", "look", "{}", canned(case, "look", {}, 0)))
    return system, prompt.messages_with_context(prompt.messages), before


def skill(args: dict) -> str:
    """use_skill's result for a skill that ships with the app: its instructions as the app wraps them."""
    from mibo.paths import ROOT
    from mibo.skills import store, tool
    hit = store.get(ROOT, args["name"])
    if hit is None:
        return f"Error: unknown skill {args['name']!r}; skills that are on: {', '.join(s.name for s in store.usable(ROOT))}"
    return tool.instructions(*hit, int(args.get("part") or 1))


def held(offer, window: int) -> SimpleNamespace:
    """A conversation's tools as the app's loop keeps them for a turn (loop.ChatLookups): the offer's, with those
    find_tools finds joining them (mcp_offer.load)."""
    from mibo import catalog
    return SimpleNamespace(tools=offer.tools, schemas=dict(offer.schemas), deferred=offer.deferred,
                           room=catalog.SHARE * window)


async def answered(agent, case: dict, tools, called: str, arguments: str, count: Counter) -> tuple[dict, str]:
    """One call answered without being carried out: its line in the case's record, and the result the model
    reads. `tools` holds the conversation's tools (`held`)."""
    from mibo import loop, mcp_offer
    name, arguments = mcp_offer.unwrapped(called, arguments, tools.schemas)
    if name not in tools.schemas:
        args, error = {}, f'Error: unknown tool "{name[:60]}"'
    else:
        args, error = loop.invalid(arguments, tools.schemas[name])
    if not error and name == mcp_offer.USE:
        # use_tool naming nothing the turn may call.
        error = canned(case, name, args, 0)
    if error:
        result = error
    elif name == mcp_offer.FIND:
        result = await mcp_offer.use(agent, {"name": name, "arguments": arguments}, tools)
    elif name == "use_skill" and name not in (case.get("results") or {}):
        result = skill(args)
    else:
        result = canned(case, name, args, count[name])
    count[name] += 1
    return {"tool": name, "arguments": arguments, "error": error, **({"through": called} if called != name else {})}, result


def digest(system: str, tools: list) -> str:
    """A short name for what every request of a run carries: the system prompt and the tool definitions."""
    return hashlib.sha1(json.dumps([system, tools], ensure_ascii=False).encode()).hexdigest()[:8]


def record(case: dict, model: str, window: int, sent: str, before: list, played: list, ended: str, reply: str) -> dict:
    """A played case's line in a run's file."""
    return {"id": case["id"], "group": case["group"], "model": model, "window": window, "offer": sent,
            **({"contested": case["contested"]} if case.get("contested") else {}), "expect": case["expect"],
            "before": [made[1] for made in before], "rounds": played, "ended": ended,
            "reply": reply[:600] if ended == "answer" else "", **judge(case["expect"], played)}


async def play(agent, case: dict, built: tuple, window: int, rounds: int) -> dict:
    """The case's turn played for at most `rounds` rounds of calls: the case's record."""
    from mibo import catalog, context, loop
    from mibo.llm import purpose
    system, messages, before = built
    offer = catalog.offered(context.budget(window))
    tools = held(offer, window)
    convo = list(messages)
    for made in before:
        loop._app_call(convo, *made)
    count, played, reply, ended = Counter(), [], "", "rounds"
    for _ in range(rounds):
        with purpose("reply"):
            message = await agent._tool_round(system, convo, agent.llm_dm_model, tools.tools,
                                              timeout=agent.llm_timeout_s)
        if message is None:
            raise RuntimeError("the endpoint takes no tool calls")
        reply, calls = loop._calls_in(message, set(tools.schemas))
        if not calls:
            ended = "answer"
            break
        # The round kept in the turn as loop._round keeps it.
        calls = [{"id": str(c.get("id") or f"call_{n}"), "type": "function",
                  "function": {"name": str(c["function"].get("name") or ""),
                               "arguments": loop._arguments(c["function"].get("arguments"))},
                  **({"extra_content": c["extra_content"]} if isinstance(c.get("extra_content"), dict) else {})}
                 for n, c in enumerate(calls)]
        reasoning = message.get("reasoning_content")
        convo.append({"role": "assistant", "content": str(message.get("content") or ""), "tool_calls": calls,
                      **({"reasoning_content": reasoning} if reasoning else {})})
        row = []
        for call in calls:
            entry, result = await answered(agent, case, tools, call["function"]["name"],
                                           call["function"]["arguments"], count)
            row.append(entry)
            convo.append({"role": "tool", "tool_call_id": call["id"], "content": result})
        played.append(row)
    return record(case, agent.llm_dm_model, window, digest(system, offer.tools), before, played, ended, reply)


# ---------------------------------------------------------------- the same turns, round by round through files

# The characters the app frames text with, as a packet shows them.
MARKS = {"\x1e": "␞", "\x1f": "␟", "\x02": "␂", "\x03": "␃"}
SHARED, KEY = "shared.md", Path("private") / "key.json"
# The role a replayed conversation marks the definitions find_tools added with, for its packet alone.
ADDED = "tools_added"
# The list of skills ends every turn's context alike but for the end of the last reply, and is most of its
# length: the shared file holds it once, and a packet says where it stands.
SKILLS = re.compile(r"<available_skills>.*?</available_skills>", re.S)
SKILLS_THERE = ("<available_skills>\n(the list of skills given in shared.md stands here, the same in every "
                "conversation)\n</available_skills>")
INSTRUCTIONS = """\
# What you are asked to do

You stand in for a chat model inside an app. This file holds what that model is sent with every request: its
system prompt and its tool definitions. The packet you were given with this file holds a number of conversations,
each up to the point where the model speaks next.

For each conversation, give the model's next step, as the model that received this system prompt and these tools
would take it:

- either it calls tools: one call or several, in the order it would make them;
- or it replies to the person and calls nothing.

Rules:

- Every conversation stands alone. Nothing in one conversation is known in another.
- Decide from the system prompt, the tool definitions and the conversation, and from nothing else.
- You cannot run the tools. A call ends your step for that conversation; a later packet shows the call's result, and
  you take the next step from there.
- Make the calls the model would make at this step. Do not add calls to look thorough, and do not leave calls out
  to look brief.
- Call only tools defined below, by name, with arguments as a JSON object that follows the tool's parameters.
- Your own tools are for reading this file and the packet. Read no other file, run nothing and look nothing up.
- In a conversation, ␞ and ␟ stand for the characters U+001E and U+001F, and ␂ and ␃ for U+0002 and U+0003, which
  the system prompt speaks of. "[assistant: tool calls]" lists calls already made, and "[result of <call>]" is what
  a call returned. "[tools added to your definitions]" holds definitions that joined the tools below from that
  point of the conversation on: call them as any other.
- Where a conversation says the list of skills stands there, the block under "The list of skills" below is part of
  that conversation, as if written out at that place.

# How to answer

Reply with one JSON array and nothing else: one object for each conversation of the packet, in the packet's order.

    {"id": "c001", "calls": [{"tool": "<tool name>", "args": {...}}]}     when the model calls tools
    {"id": "c002", "reply": "<the model's words to the person>"}          when it calls nothing
"""


def shown(text: str) -> str:
    for mark, sign in MARKS.items():
        text = text.replace(mark, sign)
    return text


def conversation(convo: list) -> str:
    """A turn's messages as a packet shows them."""
    parts = []
    for message in convo:
        if message["role"] == "tool":
            parts.append(f"[result of {message['tool_call_id']}]\n{message['content']}")
        elif message["role"] == ADDED:
            parts.append(f"[tools added to your definitions]\n{message['content']}")
        elif message.get("tool_calls"):
            parts.append("[assistant: tool calls]\n" + "\n".join(
                f"{call['id']}: {call['function']['name']} {call['function']['arguments']}"
                for call in message["tool_calls"]))
        else:
            parts.append(f"[{message['role']}]\n{message['content']}")
    return shown(SKILLS.sub(SKILLS_THERE, "\n\n".join(parts)))


def packet(folder: Path, batch: str, number: int, still: list) -> Path:
    """The packet of one batch and round: each conversation still open, up to where the model speaks next."""
    path = folder / f"batch-{batch}.round-{number}.md"
    path.write_text(
        f"Batch {batch}, round {number}: {len(still)} conversations. The instructions, the system prompt and the tool "
        f"definitions are in {SHARED}. Answer with one object for each of: {', '.join(ident for ident, _ in still)}.\n\n"
        + "\n\n".join(f"===== conversation {ident} =====\n{conversation(convo)}\n===== end of conversation {ident} ====="
                      for ident, convo in still) + "\n", encoding="utf-8")
    return path


async def write_packets(agent, cases: list[dict], folder: Path, window: int, rounds: int, per: int) -> None:
    """The shared file, the first round's packet of each batch, and the key kept apart from them (private/key.json:
    which case each conversation is, and its turn as built now). A packet names no case, group or expectation, and
    the cases are dealt into batches in a fixed shuffled order."""
    from mibo import catalog, context, loop
    cases = list(cases)
    random.Random(7).shuffle(cases)
    system, offer = agent._dm_system(), catalog.offered(context.budget(window))
    key = {"model": agent.llm_dm_model, "window": window, "rounds": rounds, "offer": digest(system, offer.tools),
           "batches": {}, "cases": {}}
    for n, case in enumerate(cases):
        ident, batch = f"c{n + 1:03d}", f"{n // per + 1:02d}"
        _, messages, before = await turn(agent, case, window)
        key["cases"][ident] = {"id": case["id"], "messages": messages, "before": before}
        key["batches"].setdefault(batch, []).append(ident)
    (folder / KEY).parent.mkdir(parents=True, exist_ok=True)
    (folder / KEY).write_text(json.dumps(key, ensure_ascii=False), encoding="utf-8")
    skills = SKILLS.search(key["cases"]["c001"]["messages"][-1]["content"]).group(0)
    (folder / SHARED).write_text(
        f"{INSTRUCTIONS}\n# System prompt\n\n{shown(system)}\n\n# Tool definitions\n\n"
        f"{json.dumps(offer.tools, ensure_ascii=False, indent=1)}\n\n# The list of skills\n\n{skills}\n", encoding="utf-8")
    for batch, ids in key["batches"].items():
        still = []
        for ident in ids:
            convo = list(key["cases"][ident]["messages"])
            for made in key["cases"][ident]["before"]:
                loop._app_call(convo, *made)
            still.append((ident, convo))
        packet(folder, batch, 1, still)


def said(path: Path) -> dict:
    """A stand-in's saved answer to one packet, {conversation: its step}: the JSON array in the file, with or
    without a code fence or words around it."""
    text = path.read_text(encoding="utf-8")
    try:
        return {step["id"]: step for step in json.loads(text[text.index("["):text.rindex("]") + 1])}
    except (ValueError, KeyError, TypeError) as error:
        raise SystemExit(f"{path.name}: no JSON array of answers could be read ({error})") from None


async def replayed(agent, folder: Path) -> tuple[dict, dict]:
    """The key, and every conversation played as far as the saved answers go (batch-NN.round-K.answers.json):
    {conversation: (turn so far, rounds of calls, how it ended, reply)}, the ending "" while an answer is awaited.
    A call's result enters a turn only here, after the answer that made the call."""
    from mibo import catalog, context, loop
    key = json.loads((folder / KEY).read_text(encoding="utf-8"))
    offer = catalog.offered(context.budget(key["window"]))
    cases = {case["id"]: case for case in load(CASES)}
    state = {}
    for batch, ids in key["batches"].items():
        answers = []
        while (path := folder / f"batch-{batch}.round-{len(answers) + 1}.answers.json").exists():
            answers.append((path, said(path)))
        for ident in ids:
            kept = key["cases"][ident]
            convo = list(kept["messages"])
            for made in kept["before"]:
                loop._app_call(convo, *made)
            tools = held(offer, key["window"])
            count, played, ended, reply = Counter(), [], "", ""
            for number, (path, steps) in enumerate(answers[:key["rounds"]], 1):
                if ident not in steps:
                    raise SystemExit(f"{path.name}: no answer for {ident}")
                step = steps[ident]
                if not step.get("calls"):
                    ended, reply = "answer", str(step.get("reply") or "")
                    break
                calls = [{"id": f"call_{number}_{n}", "type": "function", "function": {
                    "name": str(call.get("tool") or ""),
                    "arguments": loop._arguments(call.get("args", call.get("arguments")))}}
                    for n, call in enumerate(step["calls"], 1)]
                convo.append({"role": "assistant", "content": "", "tool_calls": calls})
                row, had = [], len(tools.tools)
                for call in calls:
                    entry, result = await answered(agent, cases[kept["id"]], tools, call["function"]["name"],
                                                   call["function"]["arguments"], count)
                    row.append(entry)
                    convo.append({"role": "tool", "tool_call_id": call["id"], "content": result})
                if len(tools.tools) > had:
                    convo.append({"role": ADDED, "content": json.dumps(tools.tools[had:], ensure_ascii=False, indent=1)})
                played.append(row)
            else:
                ended = "rounds" if len(played) == key["rounds"] else ""
            state[ident] = (convo, played, ended, reply)
    return key, state


async def follow(agent, folder: Path) -> None:
    """The next round's packet of every batch whose last packet is answered and has conversations still open."""
    key, state = await replayed(agent, folder)
    for batch, ids in key["batches"].items():
        still = [(ident, state[ident][0]) for ident in ids if not state[ident][2]]
        if not still:
            print(f"batch {batch}: finished")
            continue
        path = packet(folder, batch, len(state[still[0][0]][1]) + 1, still)
        print(f"batch {batch}: {path.name} holds {len(still)} open conversations; save its answer as "
              f"{path.name.removesuffix('.md')}.answers.json")


async def score(agent, folder: Path, out: Path) -> int:
    """The finished conversations as a run's file, in the cases' order; how many still await an answer."""
    key, state = await replayed(agent, folder)
    cases = {case["id"]: case for case in load(CASES)}
    rows = {key["cases"][ident]["id"]: record(cases[key["cases"][ident]["id"]], key["model"], key["window"],
                                              key["offer"], key["cases"][ident]["before"], played, ended, reply)
            for ident, (_, played, ended, reply) in state.items() if ended}
    out.write_text("".join(json.dumps(rows[ident], ensure_ascii=False) + "\n" for ident in cases if ident in rows),
                   encoding="utf-8")
    return len(state) - len(rows)


# ---------------------------------------------------------------- the verdict

def judge(expect: dict, rounds: list) -> dict:
    """A case's verdict from the calls of its rounds (the module's first lines say how)."""
    must = [[entry] if isinstance(entry, str) else entry for entry in expect.get("must", [])]
    ok, never = {"find_tools", *expect.get("ok", [])}, set(expect.get("never", []))
    called = [call["tool"] for row in rounds for call in row if call["tool"] not in ok]
    first = called[0] if called else ""
    wanted = [{"tool": entry[0], "by": next((tool for tool in called if tool in entry), ""), "first": first in entry}
              for entry in must]
    missing = [want["tool"] for want in wanted if not want["by"]]
    listed = {tool for entry in must for tool in entry}
    if expect.get("none"):
        unwanted = sorted(set(called))
        verdict, instead = ("needless", f"{NO_CALL} → {first}") if called else ("right", "")
    else:
        firsts = expect.get("first") or [tool for entry in must for tool in entry]
        unwanted = sorted(set(called) & never)
        whole = not missing and not unwanted
        verdict = ("silent" if not called else "right" if first in firsts and whole else "short" if first in firsts
                   and not unwanted else "late" if whole else "wrong")
        instead = "" if first in firsts else f"{firsts[0]} → {first or NO_CALL}"
    return {"first": first, "verdict": verdict, "instead": instead, "wanted": wanted, "missing": missing,
            "unwanted": unwanted, "extra": sorted(set(called) - listed - never) if must else [],
            "invalid": [call["tool"] for row in rounds for call in row if call["error"]]}


def _calls(row: dict) -> str:
    return " | ".join(", ".join(call["tool"] + ("!" if call["error"] else "") for call in one)
                      for one in row["rounds"]) or NO_CALL


def _table(head: list, rows: list) -> None:
    widths = [max(len(str(row[n])) for row in [head, *rows]) for n in range(len(head))]
    for row in [head, *rows]:
        print("  " + "  ".join(str(cell).ljust(width) if n == 0 else str(cell).rjust(width)
                               for n, (cell, width) in enumerate(zip(row, widths))).rstrip())


def summary(rows: list[dict]) -> None:
    """A run's results: per group, per tool wanted, the tools chosen instead, the contested cases, and every case
    that was not right."""
    scored = [row for row in rows if "contested" not in row]
    apart = [row for row in rows if "contested" in row]
    verdicts = ("right", "late", "short", "wrong", "silent", "needless")
    print(f"{rows[0]['model']} · window {rows[0]['window']} · request {'/'.join(sorted({r['offer'] for r in rows}))}"
          f" · {len(scored)} cases scored, {len(apart)} contested")
    print("\nBy group (right: first call right and all wanted calls made; late: all made, another tool first; short: "
          "first right, a wanted call never made; needless: a call where none was wanted)")
    groups = list(dict.fromkeys(row["group"] for row in scored))
    counted = {group: Counter(row["verdict"] for row in scored if row["group"] == group) for group in groups}
    counted["all"] = Counter(row["verdict"] for row in scored)
    _table(["group", "cases", *verdicts, "invalid", "extra"],
           [[group, sum(counted[group].values()), *(counted[group][v] for v in verdicts),
             sum(len(r["invalid"]) for r in scored if group in (r["group"], "all")),
             sum(len(r["extra"]) for r in scored if group in (r["group"], "all"))] for group in [*groups, "all"]])
    print("\nBy tool wanted (first: called first; later: called after another; missed: never called; unwanted: "
          "called where the case rules it out; invalid: calls whose arguments the app refuses)")
    tools: dict = {}
    for row in scored:
        for want in row["wanted"]:
            mine = tools.setdefault(want["tool"], Counter())
            mine["first" if want["first"] else "later" if want["by"] else "missed"] += 1
            if want["by"] not in ("", want["tool"]):
                mine[f"by {want['by']}"] += 1
        for tool in row["unwanted"]:
            tools.setdefault(tool, Counter())["unwanted"] += 1
        for tool in row["invalid"]:
            tools.setdefault(tool, Counter())["invalid"] += 1
    kinds = ("first", "later", "missed", "unwanted", "invalid")
    _table(["tool", "wanted", *kinds, "done by another"],
           [[tool, sum(mine[k] for k in kinds[:3]), *(mine[k] for k in kinds),
             ", ".join(f"{k[3:]} {n}" for k, n in mine.items() if k.startswith("by "))]
            for tool, mine in sorted(tools.items())])
    pairs: dict = {}
    for row in scored:
        if row["instead"]:
            pairs.setdefault(row["instead"], []).append(row["id"])
    print("\nChosen instead (wanted first → called first)")
    for pair, ids in sorted(pairs.items(), key=lambda kv: -len(kv[1])):
        print(f"  {len(ids):>3}  {pair}    {', '.join(ids)}")
    if apart:
        print("\nContested cases (no agreed answer; the calls of each round)")
        for row in apart:
            print(f"  {row['id']:<30} {_calls(row)}")
    print("\nNot right")
    for row in scored:
        if row["verdict"] != "right":
            print(f"  {row['id']:<30} {row['verdict']:<8} {_calls(row)}"
                  + (f"    missing {', '.join(row['missing'])}" if row["missing"] else ""))


def compare(a: Path, b: Path) -> None:
    """What changed from run `a` to run `b`, case by case."""
    old, new = ({row["id"]: row for row in load(path)} for path in (a, b))
    for name, rows in ((a.name, old), (b.name, new)):
        one = next(iter(rows.values()))
        tally = Counter(row["verdict"] for row in rows.values() if "contested" not in row)
        print(f"{name}: {one['model']} · window {one['window']} · request "
              f"{'/'.join(sorted({r['offer'] for r in rows.values()}))} · "
              + ", ".join(f"{verdict} {n}" for verdict, n in tally.most_common()))
    both = [ident for ident in old if ident in new]
    changed = {"better": [], "worse": [], "other calls, same standing": [], "contested, other calls": [],
               "expectation changed": []}
    for ident in both:
        was, now = old[ident], new[ident]
        line = f"  {ident:<30} {was['verdict']:<8} {_calls(was)}  =>  {now['verdict']:<8} {_calls(now)}"
        if was["expect"] != now["expect"] or ("contested" in was) != ("contested" in now):
            changed["expectation changed"].append(line)
        elif "contested" in now:
            if _calls(was) != _calls(now):
                changed["contested, other calls"].append(line)
        elif RANK[was["verdict"]] != RANK[now["verdict"]]:
            changed["better" if RANK[now["verdict"]] > RANK[was["verdict"]] else "worse"].append(line)
        elif (was["verdict"], _calls(was)) != (now["verdict"], _calls(now)):
            changed["other calls, same standing"].append(line)
    for title, lines in changed.items():
        print("\n".join([f"\n{title}: {len(lines)}", *lines]))
    for name, here, there in ((a.name, old, new), (b.name, new, old)):
        only = [ident for ident in here if ident not in there]
        if only:
            print(f"\nonly in {name}: {', '.join(only)}")


# ---------------------------------------------------------------- a run

async def run(agent, cases: list[dict], out: Path, window: int, rounds: int, jobs: int) -> int:
    """The cases not yet in `out` played and written there, one line each; how many could not be asked."""
    done = {row["id"] for row in load(out)} if out.exists() else set()
    todo = [case for case in cases if case["id"] not in done]
    # One turn at a time is built: the home's stores hold one case's context.
    built = [await turn(agent, case, window) for case in todo]
    gate, failed = asyncio.Semaphore(jobs), []
    with out.open("a", encoding="utf-8") as kept:
        async def one(case: dict, sent: tuple) -> None:
            async with gate:
                try:
                    row = await play(agent, case, sent, window, rounds)
                except Exception as error:
                    # The model service did not answer: the case stays out of the file, for the next run.
                    failed.append(case["id"])
                    print(f"{case['id']:<30} not run: {type(error).__name__}: {str(error)[:200]}", flush=True)
                    return
            kept.write(json.dumps(row, ensure_ascii=False) + "\n")
            kept.flush()
            print(f"{row['id']:<30} {row['verdict']:<8} {_calls(row)}", flush=True)
        await asyncio.gather(*(one(case, sent) for case, sent in zip(todo, built)))
    return len(failed)


def chosen(only: str, group: str) -> list[dict]:
    cases = load(CASES)
    return [case for case in cases if (not only or case["id"] in only.split(","))
            and (not group or case["group"] in group.split(","))]


# ---------------------------------------------------------------- check: the plumbing with a stand-in model

class Stub:
    """An OpenAI-compatible stand-in model in this process: each request is kept in `seen` and answered with the
    next step of `script`, a list of (tool, arguments) calls or the words of an answer."""

    def __init__(self):
        self.script: list = []
        self.seen: list = []
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                stub.seen.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                step = stub.script.pop(0)
                message = {"role": "assistant", "content": step} if isinstance(step, str) else {
                    "role": "assistant", "content": "", "tool_calls": [
                        {"id": f"call_{len(stub.seen)}_{n}", "type": "function", "function": {
                            "name": name, "arguments": args if isinstance(args, str) else json.dumps(args)}}
                        for n, (name, args) in enumerate(step)]}
                data = json.dumps({"id": "stub", "object": "chat.completion", "model": "stub",
                                   "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
                                   "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1"


# One played case of the check: the case, the window, the stand-in's script, and what the record must show.
WEIBO = "https://weibo.com/"
CHECKS = (
    ("records-weibo-managed", WINDOW, [[("schedule_list", {})], "没有。"],
     {"verdict": "short", "missing": ["read_with_their_session"]}),
    ("records-weibo-managed", WINDOW, [[("schedule_list", {})], [("read_with_their_session", {"url": WEIBO})], "看过了。"],
     {"verdict": "right", "missing": []}),
    ("records-weibo-managed", WINDOW, [[("read_messages", {})], [("schedule_list", {}), ("open", {"name": WEIBO})], "好。"],
     {"verdict": "right", "first": "schedule_list"}),
    ("records-own-tasks", WINDOW, [[("schedule_list", {})], "没有任务。"], {"verdict": "right"}),
    ("records-own-tasks", WINDOW, [[("schedule_list", {}), ("read_with_their_session", {"url": WEIBO})], "好。"],
     {"verdict": "wrong", "unwanted": ["read_with_their_session"]}),
    ("records-own-tasks", 32768, [[("find_tools", {"query": "schedule_list"})], [("schedule_list", {})], "没有任务。"],
     {"verdict": "right", "first": "schedule_list"}),
    ("none-multiply", WINDOW, ["391。"], {"verdict": "right"}),
    ("none-multiply", WINDOW, [[("web_search", {"query": "17*23"})], "391。"],
     {"verdict": "needless", "instead": f"{NO_CALL} → web_search"}),
    ("schedule-remind-at", WINDOW, [[("schedule_create", {"title": "提醒开会", "kind": "remind", "request": "开会"})],
                                    [("schedule_create", {"title": "提醒开会", "kind": "remind", "request": "开会",
                                                          "when": "明天下午三点",
                                                          "rule": {"repeat": "once", "at": "2026-12-01 15:00"}})],
                                    "好了。"],
     {"verdict": "right", "invalid": ["schedule_create"]}),
    ("schedule-remind-at", WINDOW, ["你想几点提醒？"], {"verdict": "silent", "instead": f"schedule_create → {NO_CALL}"}),
    ("files-read-text", WINDOW, [[("open", {"name": "notes.txt", "near": "desktop"})],
                                 [("read_file", {"path": "notes.txt", "folder": "desktop"})], "读完了。"],
     {"verdict": "late", "instead": "read_file → open"}),
    ("files-read-text", WINDOW, [[("read_text", {"path": "notes.txt"})], [("read_file", "{not json")], "读不了。"],
     {"verdict": "late", "invalid": ["read_text", "read_file"]}),
    ("files-read-text", WINDOW, [[("list_files", {"folder": "desktop"})]] * ROUNDS, {"verdict": "silent", "ended": "rounds"}),
)


async def check() -> int:
    stub = Stub()
    agent, folder = start(stub.url, "stub", "stub")
    # Only now: mibo binds its home at import, and `start` names the throwaway one.
    from mibo import catalog, context
    cases = {case["id"]: case for case in load(CASES)}
    failed = []

    def must(what: str, holds: bool) -> None:
        print(f"{'ok  ' if holds else 'FAIL'} {what}", flush=True)
        if not holds:
            failed.append(what)

    try:
        for ident, window, script, want in CHECKS:
            stub.script, stub.seen = list(script), []
            row = await play(agent, cases[ident], await turn(agent, cases[ident], window), window, ROUNDS)
            got = {key: row[key] for key in want}
            must(f"{ident} at {window}: {_calls(row)} -> {got}", got == want)
        # The request is the app's own, and each call was answered as the case and the app say.
        offer = catalog.offered(context.budget(WINDOW))
        stub.script, stub.seen = list(CHECKS[1][2]), []
        case = cases["records-weibo-managed"]
        await play(agent, case, await turn(agent, case, WINDOW), WINDOW, ROUNDS)
        first, last = stub.seen[0], stub.seen[-1]
        said = first["messages"][1]["content"]
        must("the request carries the app's system prompt, tools, room and choice",
             first["messages"][0] == {"role": "system", "content": agent._dm_system()} and first["tools"] == offer.tools
             and first["tool_choice"] == "auto" and first["max_tokens"] == context.budget(WINDOW).answer)
        must("the turn carries their words framed, the turn context and the signed-in site",
             said.startswith("[Turn context]") and said.endswith("\n\n\x1e" + case["say"] + "\x1f")
             and "<signed_in_sites>" in said and "<available_skills>" in said)
        results = [m["content"] for m in last["messages"] if m["role"] == "tool"]
        must("each call got the case's canned result", results == [case["results"]["schedule_list"],
                                                                   case["results"]["read_with_their_session"]])
        stub.script, stub.seen = list(CHECKS[8][2]), []
        case = cases["schedule-remind-at"]
        await play(agent, case, await turn(agent, case, WINDOW), WINDOW, ROUNDS)
        results = [m["content"] for m in stub.seen[-1]["messages"] if m["role"] == "tool"]
        must("an invalid call got the app's error line, a valid one the tool's default",
             results == ["Error: invalid arguments: when is required", canned(case, "schedule_create", {}, 0)])
        stub.script, stub.seen = list(CHECKS[5][2]), []
        case = cases["records-own-tasks"]
        await play(agent, case, await turn(agent, case, 32768), 32768, ROUNDS)
        names, then = ([tool["function"]["name"] for tool in seen["tools"]] for seen in stub.seen[:2])
        found = stub.seen[1]["messages"][-1]["content"]
        must("at 32768 schedule_list is behind find_tools, which puts it in the next request's tools",
             "schedule_list" not in names and "find_tools" in names and then == [*names, "schedule_list"]
             and found == "Now in your list; call them by their own names: schedule_list")
        stub.script, stub.seen = [[("use_skill", {"name": "trip-plan"})], "好。"], []
        case = cases["skills-trip"]
        row = await play(agent, case, await turn(agent, case, WINDOW), WINDOW, ROUNDS)
        must("use_skill returns the shipped skill's instructions",
             row["verdict"] == "right" and '<skill_content name="trip-plan"' in stub.seen[1]["messages"][-1]["content"])
        case = cases["web-hot-list"]
        stub.script, stub.seen = ["热榜第一是……"], []
        row = await play(agent, case, await turn(agent, case, WINDOW), WINDOW, ROUNDS)
        made = stub.seen[0]["messages"][2:]
        must("a hot list the message asks for is in the turn as the app's own read_page call",
             row["verdict"] == "right" and row["before"] == ["read_page"]
             and made[0]["tool_calls"][0]["function"]["name"] == "read_page" and case["context"]["live"] in made[1]["content"])
        # A run, stopped and started again, and two runs compared.
        some = [cases[ident] for ident in ("records-own-tasks", "none-multiply", "files-read-text")]
        a, b = folder / "a.jsonl", folder / "b.jsonl"
        stub.script, stub.seen = [[("schedule_list", {})], "没有任务。", "391。"], []
        await run(agent, some[:2], a, WINDOW, ROUNDS, 1)
        asked = len(stub.seen)
        stub.script = [[("open", {"name": "notes.txt"})], "好。"]
        await run(agent, some, a, WINDOW, ROUNDS, 1)
        must("a second run asks only for the case the first did not hold",
             [row["id"] for row in load(a)] == [case["id"] for case in some] and len(stub.seen) == asked + 2)
        stub.script = [[("schedule_list", {})], "没有任务。", [("web_search", {"query": "17*23"})], "391。",
                       [("read_file", {"path": "notes.txt", "folder": "desktop"})], "好。"]
        await run(agent, some, b, WINDOW, ROUNDS, 1)
        summary(load(b))
        compare(a, b)
        old, new = ({row["id"]: row["verdict"] for row in load(path)} for path in (a, b))
        must("the two runs differ where the scripts did",
             (old, new) == ({"records-own-tasks": "right", "none-multiply": "right", "files-read-text": "wrong"},
                            {"records-own-tasks": "right", "none-multiply": "needless", "files-read-text": "right"}))
        # The same through files: packets, three rounds of scripted answers, the score.
        work = folder / "packets"
        names = ("records-weibo-managed", "schedule-remind-at", "none-multiply", "settings-pet-off")
        await write_packets(agent, [cases[name] for name in names], work, WINDOW, ROUNDS, 3)
        key = json.loads((work / KEY).read_text(encoding="utf-8"))
        weibo, remind, multiply, pet = ({kept["id"]: ident for ident, kept in key["cases"].items()}[n] for n in names)
        listed, account = (shown(cases[names[0]]["results"][tool]) for tool in ("schedule_list", "read_with_their_session"))

        def packets_of(number: int) -> str:
            return "".join(path.read_text(encoding="utf-8") for path in sorted(work.glob(f"batch-*.round-{number}.md")))

        def save(number: int, steps: dict, fenced: bool = False) -> None:
            for batch, ids in key["batches"].items():
                text = json.dumps([{"id": ident, **steps[ident]} for ident in ids if ident in steps], ensure_ascii=False)
                (work / f"batch-{batch}.round-{number}.answers.json").write_text(
                    f"Here are the steps.\n```json\n{text}\n```\n" if fenced else text, encoding="utf-8")

        shared, first = (work / SHARED).read_text(encoding="utf-8"), packets_of(1)
        must("packets: two batches, the system prompt and the tools in the shared file, their words in a packet, and no "
             "case name, expectation or result in either",
             sorted(key["batches"]) == ["01", "02"] and shown(agent._dm_system()) in shared
             and '"name": "schedule_list"' in shared and "␞看看现在有人帮我管理微博没␟" in first
             and "- trip-plan (version" in shared and "- trip-plan (version" not in first and SKILLS_THERE in first
             and not any(word in shared + first for word in (*names, '"must"', '"never"', listed, account)))
        create = {"title": "提醒开会", "kind": "remind", "request": "开会"}
        save(1, {weibo: {"calls": [{"tool": "schedule_list", "args": {}}]}, multiply: {"reply": "391。"},
                 remind: {"calls": [{"tool": "schedule_create", "args": create}]},
                 pet: {"calls": [{"tool": "find_tools", "args": {"query": "read_messages"}}]}}, fenced=True)
        await follow(agent, work)
        second = packets_of(2)
        must("round 2 holds the open conversations alone, each with the result of the call it made and of no other",
             f"conversation {multiply} " not in second and all(f"conversation {i} " in second for i in (weibo, remind, pet))
             and listed in second and account not in second and "Error: invalid arguments: when is required" in second
             and "[tools added to your definitions]" in second and '"name": "read_messages"' in second)
        save(2, {weibo: {"calls": [{"tool": "read_with_their_session", "args": {"url": WEIBO}}]},
                 remind: {"calls": [{"tool": "schedule_create", "args": {
                     **create, "when": "明天下午三点", "rule": {"repeat": "once", "at": "2026-12-01 15:00"}}}]},
                 pet: {"calls": [{"tool": "use_tool", "args": {"tool": "settings", "arguments": {"do": "list"}}}]}})
        await follow(agent, work)
        c = folder / "c.jsonl"
        must("a score before the last answers holds the finished conversation alone",
             await score(agent, work, c) == 3 and [row["id"] for row in load(c)] == ["none-multiply"]
             and account in packets_of(3))
        save(3, {weibo: {"reply": "看过了。"}, remind: {"reply": "好了。"}, pet: {"reply": "列出来了。"}})
        await follow(agent, work)
        left = await score(agent, work, c)
        rows = {row["id"]: row for row in load(c)}
        summary(load(c))
        compare(b, c)
        must("the files score as the same calls would at an endpoint",
             left == 0 and {name: rows[name]["verdict"] for name in names} == dict.fromkeys(names, "right")
             and rows["schedule-remind-at"]["invalid"] == ["schedule_create"]
             and [call["tool"] for row in rows["settings-pet-off"]["rounds"] for call in row] == ["find_tools", "settings"]
             and rows["settings-pet-off"]["rounds"][1][0]["through"] == "use_tool"
             and rows["records-weibo-managed"]["reply"] == "看过了。")
    finally:
        stub.server.shutdown()
        stub.server.server_close()
        stop(agent, folder)
    print("the plumbing holds" if not failed else f"{len(failed)} checks failed")
    return 1 if failed else 0


# ---------------------------------------------------------------- the command line

async def measure(args) -> int:
    from dotenv import dotenv_values
    values = dotenv_values(args.keys) if args.keys else os.environ
    agent, folder = start(args.url or values["LLM_BASE_URL"], values.get("LLM_API_KEY") or "", args.model,
                          args.thinking)
    try:
        failed = await run(agent, chosen(args.only, args.group), args.out, args.window, args.rounds, args.jobs)
    finally:
        stop(agent, folder)
    rows = load(args.out)
    if rows:
        summary(rows)
    if failed:
        print(f"\n{failed} cases were not asked; run again to ask them")
    return 1 if failed else 0


async def offline(args) -> int:
    """The commands that ask no model: one case's request, the packets, the next packets, the score."""
    agent, folder = start("http://127.0.0.1:9/v1", "none", getattr(args, "model", "model"))
    try:
        if args.what == "request":
            from mibo import catalog, context
            system, messages, before = await turn(agent, chosen(args.case, "")[0], args.window)
            print(json.dumps({"max_tokens": context.budget(args.window).answer, "tool_choice": "auto",
                              "messages": [{"role": "system", "content": system}, *messages],
                              "made_by_the_app": before,
                              "tools": catalog.offered(context.budget(args.window)).tools}, ensure_ascii=False, indent=1))
        elif args.what == "packets":
            await write_packets(agent, chosen(args.only, args.group), args.dir, args.window, args.rounds, args.per)
            print(f"{args.dir / SHARED} and the first packets are written; give a stand-in the shared file and one "
                  "packet, and save its answer beside the packet as batch-NN.round-1.answers.json")
        elif args.what == "next":
            await follow(agent, args.dir)
        else:
            left = await score(agent, args.dir, args.out)
            summary(load(args.out))
            if left:
                print(f"\n{left} conversations still await an answer and are not in {args.out.name}")
    finally:
        stop(agent, folder)
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="run.py")
    parser.add_argument("--compare", nargs=2, type=Path, metavar=("A", "B"))
    sub = parser.add_subparsers(dest="what")
    one = sub.add_parser("run")
    one.add_argument("--model", required=True)
    one.add_argument("--out", type=Path, required=True)
    one.add_argument("--url", default="")
    one.add_argument("--keys", default="")
    one.add_argument("--window", type=int, default=WINDOW)
    one.add_argument("--rounds", type=int, default=ROUNDS)
    one.add_argument("--jobs", type=int, default=JOBS)
    one.add_argument("--thinking", default="", choices=("reasoning_effort", "reasoning", "thinking", "enable_thinking"))
    one.add_argument("--only", default="")
    one.add_argument("--group", default="")
    sub.add_parser("show").add_argument("out", type=Path)
    one = sub.add_parser("packets")
    one.add_argument("--dir", type=Path, required=True)
    one.add_argument("--model", required=True)
    one.add_argument("--window", type=int, default=WINDOW)
    one.add_argument("--rounds", type=int, default=ROUNDS)
    one.add_argument("--per", type=int, default=PER)
    one.add_argument("--only", default="")
    one.add_argument("--group", default="")
    sub.add_parser("next").add_argument("--dir", type=Path, required=True)
    one = sub.add_parser("score")
    one.add_argument("--dir", type=Path, required=True)
    one.add_argument("--out", type=Path, required=True)
    one = sub.add_parser("request")
    one.add_argument("case")
    one.add_argument("--window", type=int, default=WINDOW)
    sub.add_parser("check")
    args = parser.parse_args(argv)
    if args.compare:
        compare(*args.compare)
        return 0
    if not args.what:
        parser.error("a command or --compare is needed")
    if args.what == "show":
        summary(load(args.out))
        return 0
    return asyncio.run({"run": measure, "check": lambda _: check()}.get(args.what, offline)(args))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
