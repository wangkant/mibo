# Contributing

## Setup

```bash
git clone https://github.com/wangkant/mibo
cd mibo
python -m pip install -e ".[dev]"
mibo
```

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
| `window.yml` | Opens the app window on Linux, macOS and Windows with a stand-in model (`tools/window_smoke.py`) |
| `sandbox.yml` | The checks that need a real window, pointer or keys (`tools/sandbox/`), each system on a hosted runner of its own; reports, does not gate |
| `xplat.yml` | The cross-system checks of `tools/xplat/` on Windows, macOS, Linux X11 and Linux Wayland: bash reading, the Electron pane and Cua Driver; reports, does not gate |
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

The scripts under `tools/` that call a real model (`tools/everyday.py`, `tools/review_score.py`, `tools/memory_life.py`, `tools/recsim/` and the rest) run only on your own computer, by hand, never in CI. Give each run a scratch home of its own made by `tools/scratchhome.py`: its `settings.json` holds `LLM_BASE_URL` and `LLM_MODEL`, the API key reaches the app only through its environment (`LLM_API_KEY`), never through a file of the home or this device's credential store, and the user's folders are stood in by an empty one beside the home (`MIBO_USER_DIRS`). `python tools/scratchhome.py check DIR` lists what a run left behind. Never commit an API key. Pass `--budget` where a script takes one. `tools/sandbox/everyday.py` reads its key from `SANDBOX_MODEL_KEY` and reports itself as not run without one.

### Tests

- The suite is grouped by what it guards: `tests/floors/` (safety floors, each test listed in `tests/floors/manifest.json` and marked `floor`), `tests/layers/` (one layer through whole turns: chat, commands, programs, pages, MCP, skills, memory, recommendations), `tests/parts/` (single parts), and `tests/interface/` (the local page and its scripts against a real app in a headless browser). A test is a module-level `test_*` function; pytest is the only test dependency.
- Every test gets a home of its own in the temporary folder, no network past this device and no real credential store (`tests/conftest.py`). The shared offline harness in `tests/harness/` gives the fixtures `model` (a scripted model), `app` (the app with its token), `turn` (a whole turn) and `site` / `web` (stand-in sites); `isolated_agent(tmp, ...)` in `tests/helpers.py` is a real `Agent` whose state lives under `tmp`.
- Markers: `browser` (headless Chromium through Playwright), `window` (a real display, pointer or keys; runs only in the sandbox), `slow` and `floor`.
- Nothing Windows-only runs at import time or in a test without a stand-in: the same suite runs on Linux.

## Code layout

Paths are under `mibo/` unless noted.

| Area | Where |
|---|---|
| App, window and Settings | `cli.py`, `app/welcome.py` (local page, token, API), `app/workspace.py` (what the page works on), `app/chatroutes.py` (chat routes), `app/pagefiles.py` (the page's own files), `window/`, `static/welcome/`, `panels/` (one module per Settings section) |
| Character and chat | `engine/agent.py`, `engine/character.py`, `engine/dm.py`, `model/turns.py`, `engine/prompt.py`, `config/prompts.py`, `engine/loop.py` (one turn of tool calls), `engine/catalog.py` (the tools offered), `model/context.py` (the context budget and compaction), `model/llm.py`, `model/transport.py` (every model call, on the OpenAI SDK), `model/endpoints.py`, `model/abilities.py` (model capabilities, measured by probes), `model/modelcatalog.py` (what the bundled models.dev snapshot lists for it) |
| Memory | `recall/` (what is kept of the person and the chats): `recall/person.py`, `recall/consolidate.py` (the fold), `recall/memory.py`, `recall/memtool.py` (the reply model's memory tool), `recall/memstore.py`, `recall/chatlog.py`, `recall/pastchats.py`; `engine/retrieval.py`, `text/ranking.py`, `model/embeddings.py` |
| Recommendations and background browsing | `feed/recommend.py`, `feed/taste.py`, `feed/roam.py`, `store/library.py`, `feed/today.py`, `feed/sources/` |
| Web and built-in browser | `web/` (pages read, fetched and acted on, sites and sign-ins): `web/browsed.py` (what the person read), `web/installed_browser.py`, `web/ingestion.py` (links and pictures in a message, through the SSRF guard), `web/reach.py` (which host answers), `web/feeds.py` (RSS and Atom feeds read into finds); `window/browser.py`, `window/signwatch.py`, `engine/search.py`; `engine/surface.py`, `engine/places.py` and `engine/resolve.py` (open, look and act on pages, windows and files) |
| Other programs (Windows) | `desk/` (UI Automation), `see/` (by screenshot, where no structure can be read), `cues/` (the pointer, outline and band shown over a page or a program while Mibo works in it) |
| Commands and files | `shell/` |
| Models | `model/` (every model call and what the app knows of each model): `model/llm.py`, `model/transport.py`, `model/abilities.py`, `model/modelcatalog.py`, `model/context.py`, `model/spend.py` and `model/usage.py` (what the models cost and the monthly limit) |
| Setup | `config/`: `config/settings.py` (`AgentSettings`), `config/setup_wizard.py` and `config/setupform.py` (the first-run form and its providers), `config/openrouter_signin.py`, `config/prompts.py` |
| Safety | `safety/` (what asks, what the reviewer reads, the person's answers and standing rules): `safety/review.py` and `safety/reviewfloor.py`, `safety/crossing.py` (outside material), `safety/given.py` (addresses given), `safety/standing.py`; `guards/` (the guardrail sets) |
| Approval | `safety/acting.py` (the acting mode and what always asks), `safety/review.py`, `safety/cardwait.py`, `engine/turnon.py` with `panels/turnon.py`, `web/gate.py`, `desk/gate.py` and `desk/grants.py`, `shell/read.py` with `shell/acts.py`, `shell/paths.py` and the `shell/ps*.py` modules, `shell/bashread.py` with the `bash*.py` modules, `shell/grants.py`, `connectors/mcp_tools.py` and `connectors/mcp_floor.py` |
| Skills and MCP | `skills/`, `connectors/` (the MCP servers, their tools and the Node.js and uv they run on), `engine/mcp_offer.py` (their tools as the model meets them), `store/secretstore.py` |
| Scheduled tasks | `engine/schedule.py`, `engine/schedule_tool.py` |
| Desktop pet | `window/petchat.py`, `window/petoff.py`, `window/petshot.py`, `feed/remarks.py`, `system/activity.py`, `system/quiet.py` |
| Languages and text | `text/` (languages, locales and pure text helpers): `text/i18n.py`, `text/langs.py`, `text/chatlangs.py`, `text/textproc.py`, `text/fuzzy.py` (how well a said name matches); `locales/` |
| This computer | `system/`: `system/win32.py` and `system/uia.py` (Windows), `system/activity.py` and `system/quiet.py` (being busy, games in front) |
| Home, settings and storage | `home.py`, `store/paths.py` and the rest of `store/` (the home on disk): `store/config_env.py`, `store/settingsfile.py` (`settings.json`), `store/secretstore.py` (the credential store), `store/db.py` (`runtime/mibo.db`), `store/storage.py`, `store/appfiles.py` (the app's own files), `store/media.py`, `store/homeperms.py` (who may open the home); `config/settings.py`, `config/setup_wizard.py` |
| Packaging | `packaging/windows/` (repository root) |
| Scripts | `tools/` (repository root): measurements and checks, not shipped |

To add a setting, add it to `AgentSettings` in `config/settings.py`, read it with the `config_env` helpers and declare and describe it on `Settings` in `store/settingsfile.py`. `tests/parts/settings/test_settings_model.py` fails when a setting the code reads is missing there.

## Languages

The interface ships in ten languages: English, Simplified Chinese, Traditional Chinese, Japanese, Korean, Spanish, French, German, Portuguese (Brazil) and Russian.

- Catalogs: `mibo/locales/<code>.json`, in i18next's JSON layout. `tools/locale_gaps.py` lists what a catalog lacks; `tests/parts/catalogs/test_locales.py` fails on a gap.
- Chinese interface text is written, formal Chinese. `tools/copy_check.py` lists spoken forms; a line that is the character's or the user's own words carries a `copy: voice` comment.
- Documents: the README is translated into every language (`README.md`, `README.zh-CN.md`, `docs/readme/README.<code>.md`), each with its own Disclaimer section; English is the source, and a change of fact goes into every translation. Every other document, the changelog and commit messages are English only.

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
| `windows-installer` | Needs `build`. `packaging/windows/build.ps1`: PyInstaller, then Inno Setup, giving `mibo-X.Y.Z-setup.exe`. Installs it silently and starts it, then installs a copy of the commit versioned 0.0.0 and checks that it updates itself to this installer from inside the app (`tools/update_e2e.py`) |
| `macos-app` | Needs `build`. The same PyInstaller spec, giving an unsigned `mibo-X.Y.Z-macos-arm64.dmg`; the app is copied out of the image and started |
| `pypi` | Needs `build` and both app jobs. Publishes the sdist and the wheel to PyPI by trusted publishing (the `pypi` environment) |
| `github-release` | Needs all of the above. Writes `SHA256SUMS.txt` for the two installers, signs it with the `RELEASE_SIGNING_KEY` secret (`SHA256SUMS.txt.sig`; without the secret the release carries the checksums alone) and creates the GitHub Release for the tag with the installers, both checksum files and the notes |

Nothing is published unless the suite, the wheel and both apps pass. A manual run from a branch builds the files as workflow artifacts and publishes nothing. To build the installer locally:

```powershell
powershell -ExecutionPolicy Bypass -File packaging\windows\build.ps1   # dist\mibo-X.Y.Z-setup.exe
```
