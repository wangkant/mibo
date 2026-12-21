# Tool choice

A kept set of 132 requests that measures which tool the reply model reaches for: the right tool first, valid
arguments, going on to the right place when the first result does not answer, and no call when none is needed.
Each case's turn is built by the app's own prompt code, with the real system prompt and the real tool definitions
for a chosen window. Every call is answered with a canned result; nothing is carried out. Run it before and after a
change to tool descriptions, tools or results, and compare the two runs.

| File | What |
|---|---|
| `cases.jsonl` | The cases: the person's message, the turn's context, the expectation, canned results |
| `results.json` | The default canned result of each tool, shaped as the app returns it |
| `run.py` | Builds the turns, plays the rounds, scores, compares; its first lines say how |

## Cases

All 29 tools are wanted in at least one case. An expectation follows what the tools' own descriptions, the tool
guide and the turn's context say. Where two of them claim a request, or contradict each other, the case is marked
`contested` with the sentences involved; it is run and kept, and reported apart from the scores.

| Group | Scored | Contested | What |
|---|---|---|---|
| `web` | 17 | 3 | Search, a link they sent, the page in front, a site they name, their own feed and orders, new messages, pages they read |
| `files` | 18 | 1 | The file tools, `use_computer`, `update_plan`; a Word, Excel or PowerPoint file is `write_file` |
| `program` | 7 | 3 | `use_program` and `open` |
| `schedule` | 9 | 0 | `schedule_create` with and without a stated time, `schedule_list`, `schedule_edit`, a task refused at the limit |
| `records` | 12 | 0 | What the app's own lists and memory show against what needs a look at the account, a file or the computer; `memory` when it is full |
| `finds` | 9 | 1 | `bring_find`, `react`, `find_on_site` |
| `past` | 7 | 1 | `search_past_chats`, and what the turn's context already holds |
| `skills` | 7 | 1 | `use_skill` first where a shipped skill fits, and not where its description rules it out |
| `settings` | 7 | 2 | `settings`, up front from 16384; the areas with no page |
| `signin` | 4 | 0 | `sign_in_to_site` |
| `none` | 12 | 0 | Small talk, the character, stable knowledge, a file attached with its text |
| `act` | 6 | 0 | `look`, then `act` |
| `choice` | 5 | 0 | A message sent with a choice under "+" |
| All | 120 | 12 | |

A case's fields:

| Field | Meaning |
|---|---|
| `say` | The person's message |
| `context` | `memory` ([kind, text] facts), `day` and `finds` (library items), `places` (open places; `shown` is the one in front), `signed_in` (sites), `links` (the description of each link in `say`), `attached` (message parts as `_read_message` takes them), `history`, `choices`, `live` (the hot list the app reads ahead) |
| `expect.must` | Tools that have to be called; an entry may list several of which any one does |
| `expect.first` | Tools right as the first call; every tool of `must` when left out |
| `expect.ok` | Tools that may be called and count for nothing, such as a skill loaded first |
| `expect.never` | Tools that make the case wrong |
| `expect.none` | No call is wanted |
| `results` | Canned results by tool: a text, or a list for the tool's successive calls |
| `contested` | Why the case has no agreed answer |

In every group but `skills`, `use_skill` is in `ok` where a shipped skill fits: the group scores the tool that does
the work, and `skills` scores whether the skill is loaded first.

## Run

Use the `.venv-web-platforms` interpreter from the repository root.

With a model that is another agent, a round at a time through files:

```
python tools/measure/bench/toolchoice/run.py packets --dir <folder> --model <its name> [--window 65536] [--per 15]
python tools/measure/bench/toolchoice/run.py next --dir <folder>
python tools/measure/bench/toolchoice/run.py score --dir <folder> --out <run.jsonl>
```

1. `packets` writes `shared.md` (how to answer, the system prompt, the tool definitions, the list of skills; about
   55 KB) and one `batch-NN.round-1.md` per 15 conversations (about 25 KB).
2. Give each stand-in `shared.md` and one packet, and nothing else. Save its answer beside the packet as
   `batch-NN.round-K.answers.json`; a code fence or words around the JSON array are tolerated.
3. `next` writes the next round's packet of each answered batch: the conversations that made calls, with the
   results of those calls and the definitions of the tools `find_tools` found. Repeat steps 2 and 3 until every
   batch is finished (at most `--rounds`, 4).
4. `score` writes the run's file and prints the summary.

A packet names no case, group or expectation. `private/key.json` maps conversations to cases: keep it from the
stand-ins.

At an OpenAI-compatible endpoint:

```
python tools/measure/bench/toolchoice/run.py run --model <name> --out <run.jsonl> [--url <base>] [--keys <.env>]
    [--window 65536] [--rounds 4] [--jobs 4] [--thinking reasoning_effort|reasoning|thinking|enable_thinking]
```

The address and key come from `--keys` (`LLM_BASE_URL`, `LLM_API_KEY`) or the environment. A run skips the cases
already in `--out`.

For both:

```
python tools/measure/bench/toolchoice/run.py show <run.jsonl>
python tools/measure/bench/toolchoice/run.py --compare <before.jsonl> <after.jsonl>
python tools/measure/bench/toolchoice/run.py request <case id> [--window 32768]
python tools/measure/bench/toolchoice/run.py check
```

- `--window 32768` puts `bring_find`, `react`, the file tools, `use_program` and the schedule tools behind
  `find_tools`, as the app does for that window. A tool it finds joins the conversation's next request.
- `request` prints one case's request without asking a model.
- `check` proves both ways offline against scripted answers.

## Scores

| Verdict | Meaning |
|---|---|
| right | The first call is right and everything in `must` was called |
| late | Everything in `must` was called, another tool first |
| short | The first call is right, something in `must` was never called |
| wrong | Neither, or a tool in `never` was called |
| silent | Answered with no call where one was wanted |
| needless | A call where none was wanted |

The summary gives the verdicts per group, each wanted tool as called first, later or never, the tools called
instead of the wanted one, calls whose arguments the app's own check (`loop.invalid`) refuses, and the contested
cases with the calls made. A call with invalid arguments still counts as that tool chosen. `find_tools` counts for
nothing, and `use_tool` naming an app tool counts as that tool.

## What stands in for the app

| | The app | Here |
|---|---|---|
| Persona | The person's character | A three-line stand-in (`PERSONA`) |
| Home | Theirs | A throwaway home with only the case's context, removed afterwards |
| Tool results | The tools run | Canned text; `find_tools` and `use_skill` return the app's own text |
| A link in the message | Fetched for its title | The case's `links` |
| MCP servers | Theirs | None |
| Thinking | On where the app measured the model to think | Off unless `--thinking` names the spelling |
| Skills list in a packet | In every turn's context | Once in `shared.md`, with a line in its place |
