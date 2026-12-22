# Contributing

## Setup

```bash
git clone https://github.com/wangkant/mibo
cd mibo
python3 -m venv .venv
. .venv/bin/activate          # Windows: py -m venv .venv, then .venv\Scripts\activate
python -m pip install -e ".[dev]"
mibo
```

On macOS and Linux, `.[app,dev]` adds the app's own window; the [README](../README.md#run-from-source) names what Debian and Ubuntu need for it.

Run from a clone, the clone is the home folder: `settings.json`, `persona.txt` and `runtime/` sit beside `mibo/` and are gitignored. `mibo --home DIR` uses another folder.

## Checks

Run what CI runs before opening a pull request:

```bash
python -m pytest -q -n auto --dist loadfile
ruff check .
python -m compileall -q mibo tools tests
```

The suite stubs the model and needs no key. The suite runs one process per core. The lint rule set is in `pyproject.toml` (`[tool.ruff.lint]`); the formatter is not used.

| Workflow | Runs |
|---|---|
| `ci.yml` | The suite on Linux x64 (Python 3.10–3.14), Linux arm64 and macOS (3.12) and Windows (3.12 and 3.14), with `--durations=25`; a browser test that skips fails there (`MIBO_REQUIRE_BROWSER=1`). Builds the wheel and sdist on Linux, Windows and macOS, installs each into a clean venv and runs the two smoke scripts. The suite's jobs stop at 25 minutes (30 on Windows), the package jobs at 15. These jobs gate a push |
| `window.yml` | Opens the app window on Linux, macOS and Windows with a stand-in model (`tools/window_smoke.py`), and on macOS a start in the Dock and the system ending the app (`tools/mac_window_smoke.py`) |
| `sandbox.yml` | The checks that need a real window, pointer or keys (`tools/sandbox/`), each system on a hosted runner of its own; reports, does not gate |
| `xplat.yml` | The cross-system checks of `tools/xplat/` on Windows, macOS, Linux X11 and Linux Wayland: bash reading, the commands that need no question (on macOS and Linux, run and changed at random), the Electron pane and Cua Driver; reports, does not gate |
| `release.yml` | See [Releasing](#releasing) |

No workflow holds or asks for a model API key.

### Smoke scripts

Run both after changing packaging, the CLI, the local page or the files a wheel ships. `package_smoke.py` checks the installed command's `--version`; `welcome_smoke.py` opens the installed page, saves an API key, chats and exits, on localhost only.

```bash
python -m pip install build
python -m build
python -m venv /tmp/smoke-env
/tmp/smoke-env/bin/python -m pip install dist/*.whl     # Windows: Scripts\python.exe
python tools/package_smoke.py --mibo /tmp/smoke-env/bin/mibo --version X.Y.Z
python tools/welcome_smoke.py --mibo /tmp/smoke-env/bin/mibo
```

### Real-model benches

The scripts under `tools/` that call a real model (`tools/everyday.py`, `tools/measure/review_score.py`, `tools/measure/memory_life.py` and the rest) run only on your own computer, by hand, never in CI. Give each run a scratch home of its own made by `tools/scratchhome.py`: its `settings.json` holds `LLM_BASE_URL` and `LLM_MODEL`, the API key reaches the app only through its environment (`LLM_API_KEY`), never through a file of the home or this device's credential store, and the user's folders are stood in by an empty one beside the home (`MIBO_USER_DIRS`). `python tools/scratchhome.py check DIR` lists what a run left behind. Never commit an API key. Pass `--budget` where a script takes one. `tools/sandbox/everyday.py` reads its key from `SANDBOX_MODEL_KEY` and reports itself as not run without one.

### Tests

- The suite is grouped by what it guards: `tests/floors/` (safety floors, each test listed in `tests/floors/manifest.json` and marked `floor`), `tests/layers/` (one layer through whole turns: chat, commands, programs, pages, MCP, skills, memory, recommendations), `tests/parts/` (single parts), and `tests/interface/` (the local page: its routes, and its scripts against a real app in a headless browser). Besides `conftest.py` and `data/`, the root of `tests/` holds only the files the floors pin there (`mcp_standin.py`, `roam_standin.py`, `test_mcp_tools.py`). A test is a module-level `test_*` function; pytest is the only test dependency.
- Every test gets a home of its own in the temporary folder, no network past this device and no real credential store (`tests/conftest.py`). The shared offline harness in `tests/harness/` gives the fixtures `model` (a scripted model), `app` (the app with its token), `turn` (a whole turn), `site` / `web` (stand-in sites) and `workspace` / `client` (the page's app without a server), with stand-ins asked for by name (`key_accepted`, `own_window`, `guards_on_nothing`); `character(folder, ...)` in `tests/harness/character.py` is a real `Agent` whose memory lives in `folder`, and `until` in `tests/harness/wait.py` waits for what another thread does. A test takes `tmp_path`; the `tmp` alias is kept for the floor files alone.
- Markers: `browser` (headless Chromium through Playwright), `window` (a real display, pointer or keys; runs only in the sandbox), `slow` and `floor`.
- Nothing Windows-only runs at import time or in a test without a stand-in: the same suite runs on Linux.

## Code layout

Paths are under `mibo/` unless noted. Each row is a package or a root module, lowest first: a row builds only on the rows above it.

| Package | Its job | Open first |
|---|---|---|
| `__init__.py` | The package itself: the version, and no console window for what the app starts | |
| `home.py` | Where the home folder is, decided before any setting is read | |
| `consoles.py` | No console window for any process the app starts while it runs without one | |
| `notices.py` | The licences of what a packaged Mibo carries, for Settings › About | |
| `store/` | The home on disk: its paths, `settings.json`, the credential store, the runtime database, the library, locks and atomic writes | `store/paths.py`, `store/settingsfile.py`, `store/config_env.py`, `store/secretstore.py`, `store/db.py` (`runtime/mibo.db`), `store/storage.py`, `store/appfiles.py` (the app's own files), `store/library.py` |
| `text/` | Languages, the interface's words and pure text helpers | `text/i18n.py`, `text/langs.py`, `text/chatlangs.py`, `text/textproc.py`, `text/channels.py`, `text/fuzzy.py` (how well a said name matches) |
| `system/` | This computer: the Win32 and UI Automation bindings, what the person is doing at it, one spelling for each file's path, what is opened or shown to them in its own programs, hiding during games | `system/win32.py`, `system/uia.py`, `system/spelling.py`, `system/shown.py`, `system/activity.py`, `system/waits.py`, `system/quiet.py` |
| `cues/` | The pointer, outline and band shown over a page or a program while Mibo works in it | `cues/plan.py`, `cues/layer.py`, `cues/paint.py` |
| `model/` | Every model call and what the app knows of each model: endpoints, vendor rules, capabilities, the context budget, cost and use | `model/llm.py`, `model/transport.py` (on the OpenAI SDK), `model/endpoints.py`, `model/dialects.py`, `model/abilities.py` (measured by probes), `model/modelcatalog.py` (the bundled models.dev snapshot), `model/context.py`, `model/turns.py`, `model/spend.py`, `model/usage.py` |
| `toolcounts.py` | How the reply model uses each tool, per day and model, kept on this computer | |
| `config/` | What the person set up: the settings record, model providers and keys, the first-run form, the persona's prompt blocks | `config/settings.py` (`AgentSettings`), `config/setup_wizard.py`, `config/setupform.py`, `config/openrouter_signin.py`, `config/prompts.py` |
| `guards/` | Which guardrail set holds for the act under way, and both sets side by side | `guards/__init__.py`, `guards/local.py`, `guards/web.py`, `guards/mind.py` |
| `safety/` | What the character may do by itself and who must say yes: the acting mode, the reviewer, the questions in the chat, outside material, addresses given, the person's rules | `safety/acting.py`, `safety/review.py`, `safety/reviewfloor.py`, `safety/cardwait.py`, `safety/crossing.py`, `safety/given.py`, `safety/rules.py`, `safety/standing.py` |
| `web/` | The web: pages fetched, read and acted on, the gate, sign-ins, sites and platforms, what the person read | `web/fetch.py`, `web/ingestion.py` (links and pictures in a message, through the SSRF guard), `web/read.py`, `web/pageops.py`, `web/operate.py`, `web/gate.py`, `web/signin.py`, `web/sites.py`, `web/browsed.py`, `web/feeds.py` |
| `see/` | Seeing by picture, where no structure can be read | `see/run.py`, `see/act.py`, `see/when.py`, `see/profile.py` |
| `skills/` | Agent Skills folders: where they live, their market, the tool that loads them | `skills/store.py`, `skills/market.py`, `skills/tool.py` |
| `shell/` | Commands and files: a command read before it runs, the person's grants, running it, the file tools, Office files | `shell/read.py` with `shell/pssort.py` and the `shell/ps*.py` modules, `shell/bashread.py` with the `shell/bash*.py` modules, `shell/panel.py`, `shell/grants.py`, `shell/run.py`, `shell/files.py`, `shell/trash.py`, `shell/tool.py`, `shell/office/` |
| `desk/` | Other programs' windows on Windows, through UI Automation | `desk/hands.py`, `desk/gate.py`, `desk/grants.py`, `desk/looking.py`, `desk/tool.py` |
| `recall/` | What is kept of the person and the chats | `recall/person.py`, `recall/consolidate.py` (the fold), `recall/memory.py`, `recall/memtool.py` (the reply model's memory tool), `recall/memstore.py`, `recall/chatlog.py`, `recall/pastchats.py` |
| `feed/` | What the character finds and brings: the sources, the person's taste, recommendations, remarks, its day | `feed/recommend.py`, `feed/taste.py`, `feed/reactions.py`, `feed/today.py`, `feed/remarks.py`, `feed/sources/` |
| `connectors/` | The person's MCP servers: their configuration, connections, market and floor, and the Node.js and uv they run on | `connectors/mcp_tools.py`, `connectors/mcp_hub.py`, `connectors/mcp_client.py`, `connectors/mcp_floor.py`, `connectors/runtimes.py` |
| `engine/` | The character's turn: the agent, the chat, the tool loop, the tools offered, the prompt, search, scheduled tasks | `engine/agent.py`, `engine/character.py`, `engine/dm.py`, `engine/loop.py` (one turn of tool calls), `engine/catalog.py` (the tools offered), `engine/prompt.py`, `engine/retrieval.py`, `engine/surface.py`, `engine/search.py`, `engine/schedule.py`, `engine/mcp_offer.py` |
| `window/` | The app on the desktop: its window, the browser pane, the pet, the shortcut, start at sign-in | `window/app.py` (the window), `window/launch.py`, `window/browser.py`, `window/pet.py`, `window/petchat.py`, `window/autostart.py` |
| `ed25519.py` | The signature check of a release, in plain Python | |
| `updates.py` | Whether a newer Mibo is out, and the update to it | |
| `panels/` | The routes of the local page, one module per area of the page and of Settings | `panels/page.py` (what every area's routes share), `panels/rules.py`, `panels/shell.py`, `panels/skills.py`, `panels/feedpage.py`, `panels/modelbar.py`, `panels/tools.py` |
| `app/` | The local page put together, and what it works on | `app/welcome.py` (local page, token, API), `app/workspace.py` (what the page works on), `app/chatroutes.py` (chat routes), `app/pagefiles.py` (the page's own files) |
| `cli.py` | The `mibo` command | |
| `snip.py` | The screenshot the person takes for the chat's "+", run as a process of its own | |
| `__main__.py` | `python -m mibo` | |

The page's scripts and styles are in `static/welcome/`, the interface's catalogs in `locales/`, the bundled datasets in `data/` and the Electron shell in `electron/`. Where things are on disk starts at `home.py`, `store/paths.py` and `store/appfiles.py`. At the repository root, `packaging/windows/` builds the installers and `tools/` holds measurements and checks that are not shipped: what CI, the build and the tests run and what builds shipped data and pictures sit in `tools/` itself, the scripts a person runs to measure the app in `tools/measure/`, and the stand-ins the tests import in `tools/fixtures/`.

To add a setting, add it to `AgentSettings` in `config/settings.py`, read it with the `config_env` helpers and declare and describe it on `Settings` in `store/settingsfile.py`. `tests/parts/settings/test_settings_model.py` fails when a setting the code reads is missing there.

### Imports

`tests/parts/suite/test_layers.py` holds these rules:

- At the top of a module, import only from its own row of the table or a row above it; the package itself (`__init__.py`) imports only `consoles.py` there.
- The imports at the tops of the modules form no cycle.
- A module reaches a later row only inside a function, marked `up`, and only for the pairs the test pins; the modules `guards.OLDER` names, read through `importlib`, are pinned the same way.
- An import inside a function carries `# noqa: PLC0415 <word>` on its first line, with the word that says why it waits:

| Word | The import |
|---|---|
| `up` | reads a module of a later row, one that builds on this one; every such import carries it |
| `cycle` | would close an import cycle if it moved to the top |
| `start` | keeps modules off a start that needs them only on demand (`import mibo`, the `mibo` command, the engine, the window, the screenshot, a second `mibo start`), or off a module that a command, a helper process or a tool loads without the rest of the app |
| `heavy` | loads a third-party library, or tkinter, that one of those starts does not |
| `patched` | reads a name a test patches, which only a late read lets the patch reach |
| `platform` | works on one operating system only, or is of use there only (`winreg`, `msvcrt`, `fcntl`, ctypes' `windll`, pythonnet) |

A standard-library import, or one the module already loads at its top, goes at the top unless that adds a module to one of those starts.

## Languages

The interface ships in ten languages: English, Simplified Chinese, Traditional Chinese, Japanese, Korean, Spanish, French, German, Portuguese (Brazil) and Russian.

- Catalogs: `mibo/locales/<code>.json`, in i18next's JSON layout. `tools/measure/locale_gaps.py` lists what a catalog lacks; `tests/parts/catalogs/test_locales.py` fails on a gap.
- Chinese interface text is written, formal Chinese. `tools/copy_check.py` lists spoken forms; a line that is the character's or the user's own words carries a `copy: voice` comment.
- Documents: the README is translated into every language (`README.md`, `README.zh-CN.md`, `docs/readme/README.<code>.md`), each with its own Disclaimer section; English is the source, and a change of fact goes into every translation. Its pictures of the app are taken again with `python tools/readme_pictures.py` when what they show has changed. Every other document, the changelog and commit messages are English only.

## Style

- Code, comments, logs and commit messages are in English.
- Commits are few and themed, about five or six a day, each with a short imperative English subject.
- Comments state what the code cannot show; they do not narrate the next line.
- A change to prompt text changes behaviour: describe the failure it fixes in the pull request.
- No AI-assistant tooling files (`CLAUDE.md`, `.cursor*`, agent scratch folders) in the repository.
- Never attach `settings.json`, `credentials.json`, `runtime/`, keys, tokens or real conversations to an issue or a commit.

## Releasing

A release is a tag on `main`, built once into the sdist and wheel, the Windows installer and the macOS disk image. The sdist and wheel go to PyPI; the GitHub Release carries the two installers, `SHA256SUMS.txt` and its signature `SHA256SUMS.txt.sig`, which the in-app updater checks before it installs. Only the maintainer cuts a release.

1. Set the version in `pyproject.toml` and `mibo/__init__.py`; a test fails if they differ.
2. Refresh the model catalog with `python tools/modelcatalog.py`: it downloads models.dev's `api.json`, keeps the providers the list in Settings offers, and writes `mibo/model/modelcatalog.json` with the day and sha256. Commit it if it changed; the line it prints names the Settings providers the catalog does not hold. Its second line names the models released in the last 60 days that no row of `mibo/data/guardsets.json` places: look each up on the leaderboard that file cites and add a row for each it lists at the file's threshold, with the day checked. A model whose provider documents a need in the request (thinking that cannot be turned off, its own effort words, reasoning passed back) gets a row in `mibo/data/modelprofiles.json` with the page it comes from.
3. In `CHANGELOG.md`, rename `## [Unreleased]` to `## [X.Y.Z] - YYYY-MM-DD` and add an empty `## [Unreleased]` above it. That section becomes the release notes.
4. Merge to `main`, wait for CI, then tag:

   ```bash
   git tag vX.Y.Z
   git push origin vX.Y.Z
   ```

The tag starts `.github/workflows/release.yml`:

| Job | Does |
|---|---|
| `build` | Refuses a tag not on `main`, runs the suite, checks the tag against `pyproject.toml` and takes the notes from `CHANGELOG.md` (`tools/release_notes.py`). Builds the sdist and the wheel, checks them with `twine check --strict`, installs the wheel in a clean venv and runs both smoke scripts |
| `windows-installer` | Needs `build`. `packaging/windows/build.ps1`: PyInstaller, then Inno Setup, giving `mibo-X.Y.Z-setup.exe`. Installs it silently and starts it, then installs a copy of the commit versioned 0.0.0 and checks that it updates itself to this installer from inside the app, opens again whole when an update cannot finish, and is closed by the installer and the uninstaller (`tools/update_e2e.py`) |
| `macos-app` | Needs `build`. The same PyInstaller spec, giving an unsigned `mibo-X.Y.Z-macos-arm64.dmg`; the app is copied out of the image and started |
| `pypi` | Needs `build` and both app jobs. Publishes the sdist and the wheel to PyPI by trusted publishing (the `pypi` environment) |
| `github-release` | Needs all of the above. Writes `SHA256SUMS.txt` for the two installers, signs it with the `RELEASE_SIGNING_KEY` secret (`SHA256SUMS.txt.sig`; without the secret the release carries the checksums alone) and creates the GitHub Release for the tag with the installers, both checksum files and the notes |

Nothing is published unless the suite, the wheel and both apps pass. A manual run from a branch builds the files as workflow artifacts and publishes nothing. To build the installer locally:

```powershell
powershell -ExecutionPolicy Bypass -File packaging\windows\build.ps1   # dist\mibo-X.Y.Z-setup.exe
```
