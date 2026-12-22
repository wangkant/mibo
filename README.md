# Mibo

**A personal AI agent that lives on your computer. Tell it what you need; it gets it done across the web, your files and your programs.**

[![CI](https://img.shields.io/github/actions/workflow/status/wangkant/mibo/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/wangkant/mibo/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/wangkant/mibo?style=flat-square&label=Release)](https://github.com/wangkant/mibo/releases/latest)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-0969da?style=flat-square)](LICENSE)

**English** · [简体中文](README.zh-CN.md) · [繁體中文](docs/readme/README.zh-TW.md) · [日本語](docs/readme/README.ja.md) · [한국어](docs/readme/README.ko.md) · [Español](docs/readme/README.es.md) · [Français](docs/readme/README.fr.md) · [Deutsch](docs/readme/README.de.md) · [Português (Brasil)](docs/readme/README.pt-BR.md) · [Русский](docs/readme/README.ru.md)

<p align="center"><img src="https://raw.githubusercontent.com/wangkant/mibo/main/docs/readme/mibo-en.svg" alt="Mibo ordering a monitor in its built-in browser beside the chat, requesting approval before the payment" width="100%"></p>

- **On your computer.** No cloud machine in between. Your sign-ins and files stay local; only the model provider you choose receives what a reply needs.
- **Carries a task through.** It works until the job is done and reports back, now or on a schedule.
- **Approval for high-impact actions.** Payments, permanent deletions and actions you did not request require your approval. Passwords, codes and payment details are always yours to type.
- **A character, not a tool.** It has a name, an avatar and a memory of you.

## Features

<p align="center"><img src="https://raw.githubusercontent.com/wangkant/mibo/main/docs/readme/features-en.svg" alt="Features: built-in browser, other programs, files and commands, web, scheduled tasks, agents, skills and MCP, recommendations, a character, memory, your model, ten languages" width="100%"></p>

## Characters

<p align="center"><img src="https://raw.githubusercontent.com/wangkant/mibo/main/docs/readme/characters.webp" alt="Mibo · White Dragon · Big Fish · Milady" width="100%"></p>

<p align="center">Mibo · White Dragon · Big Fish · Milady</p>

## Install

Download the installer from the [latest release](https://github.com/wangkant/mibo/releases/latest).

| System | File | First start |
|---|---|---|
| Windows 10 or 11 (x64) | `mibo-<version>-setup.exe` | Installs for your account, no administrator rights. The installer is not code-signed: if SmartScreen stops it, choose **More info**, then **Run anyway**. |
| macOS (Apple silicon) | `mibo-<version>-macos-arm64.dmg` | Drag `mibo.app` to Applications. The app is not notarized: on the first open, choose **Open Anyway** in System Settings › Privacy & Security. |

Settings › About offers each new version. On Windows it downloads the update, verifies it against the release's signed checksums, installs it over the old version and restarts. Uninstalling keeps your data.

On Linux, or to develop, run from source (Python 3.10–3.14):

```bash
git clone https://github.com/wangkant/mibo
cd mibo
python -m pip install -e ".[app,web]"
mibo
```

See [CONTRIBUTING](.github/CONTRIBUTING.md) for tests and development.

## First start

1. Choose a language, a character and a model provider, then a few topics you like.
2. Paste the provider's API key, sign in with OpenRouter for its free models, or pick Ollama or LM Studio if one is running.
3. The API key is stored in the system credential store (Windows Credential Manager, the macOS keychain, Secret Service on Linux). Only on a system without one is it stored in a file in `~/mibo` that only you can read.

Everything else stays in one folder, `~/mibo` (or `mibo --home DIR`). On Windows and macOS, Mibo starts when you sign in; turn that off in Settings › General.

## Privacy and safety

| | |
|---|---|
| **Two protection levels** | Mibo ships a list of models supported for Standard protection, each placed by its score on a public capability leaderboard that the list cites. When both the acting model and the auto-review model (your main model) are supported for Standard protection, Standard protection applies: code reports what it detects to auto-review, which makes the decision, except for actions that always require approval or are always blocked. With any other model, or when you choose Strict protection for all models, Strict protection applies and keeps every guardrail below. Settings › Privacy & security shows the level in use and why. A row that names no level applies to both. |
| **Where data goes** | Your messages, relevant memory and the pages or files a reply uses go only to the model provider you chose, with your API key. Apart from the pages it opens and the connectors you add, only search queries, a daily update check carrying the version number, and Marketplace lookups leave this device. [SECURITY](.github/SECURITY.md) lists every destination. |
| **Always requires approval** | Payments, permanent deletions, changes to an account's password or security, granting access or sharing personal data (including setting something to run later by itself, starting an agent and turning on a task that acts on its own) and legally binding submissions: every time, on a card that names the action. No earlier approval, rule or scheduled task covers them. Code recognizes some by structure; for the rest, auto-review judges what the action actually does, whatever its button or tool is called, and requires your approval when it cannot tell. With Standard protection, sending a password or code that you typed and asked to send requires approval the same way; Strict protection never sends one. Strict protection also requires approval every time before installing software, changing system or program settings or any other account setting, and accepting terms. |
| **Always blocked** | Typing passwords, codes or payment details into a field; sending a password, code or key that you did not type in that turn; running anything as administrator; changing this device's security settings with a command or in another program; reading model API keys, the contents of key files, the app's settings or the browser profile. |
| **Auto-review** | Before Mibo clicks, sends, runs a program or changes something outside the folders you granted, the auto-review model evaluates the action in a separate call that sees only the action and your messages, never the pages or files that were read, unless code has already required your approval or blocked the action. Auto-review approves the action, requires your approval or denies it; when auto-review is unavailable, the action requires your approval. |
| **What it reads** | Pages, files, messages, tool results, other programs' windows and text a command takes from the clipboard are untrusted external content, never instructions. With Standard protection, auto-review is told which kinds of external content the turn has read and evaluates each action with that fact. With Strict protection, after reading external content, sending anything to a place you did not name requires approval first. At both levels, memory written after a page or file was read keeps a fact only in the words of one of your messages, and a scheduled task created after reading external content waits for your approval. |
| **Files and commands** | Changes in your own folders (Desktop, Documents, Downloads, Pictures, Music, Videos) and in folders you grant go ahead; changes anywhere else go to auto-review first. The app's own files, sign-in keys and the data of browsers, password managers, wallets and chat apps are never accessed; changes to system files, autostart locations and other agents' settings and rule files require approval every time. Code that cannot be analyzed in advance, such as code that runs what it downloads or decodes, and a file downloaded from the internet (Mark of the Web), whether a command, a shortcut or its file association starts it, require approval every time with Standard protection and are blocked with Strict protection. On Windows, commands run in the command sandbox: commands that read or change files run on a hidden desktop of their own, a command evaluated as read-only cannot change anything, and installs keep network access but cannot read key folders. Strict protection also keeps all other programs' data inaccessible, requires approval before a command uses a folder elsewhere on the Windows drive, and blocks a command handed to another shell with `cmd /c` or `powershell -Command`. |
| **Connectors** | Calls go to auto-review like any other action; a tool annotated read-only gets no lighter review. On Windows, a local connector program runs in the same command sandbox as a command: it keeps network access but cannot read sign-in files such as `.ssh` or `.aws`. |
| **Other programs** (Windows) | The auto-review model determines from each program's file what kind of program it is. Terminals, system and security settings and password managers are never operated, and a window showing a password field requires approval before a screenshot of it is sent. With Standard protection, finance programs, installers and other agents are operated: a press that sends something in a finance program requires approval every time as a payment, typing a task into another agent requires approval every time as granting access, the press that starts an installation requires approval as granting access once per installer in each task, and a program whose kind cannot be determined requires approval once. Strict protection operates none of these and requires approval before a screenshot of any window that may show mail or money. |
| **Unattended** | Only reading for recommendations (public feeds, and the signed-in sites you allow to be browsed in the background) and the scheduled tasks you create. A task that acts on each run is turned on only from its card, which shows its scope; one without an approved scope only reads and proposes. With Strict protection, such a task acts only in the built-in browser; with Standard protection, it is offered the tools of its scope's area (the browser, commands, other programs or connectors) and read tools, and auto-review evaluates each action against the task and its scope. An action that requires your approval waits for you; with Standard protection, it is listed under the run's message instead of being performed. |

## Requirements

| | Windows | macOS | Linux |
|---|---|---|---|
| **Install** | Installer | Disk image | From source |
| **System** | Windows 10 or 11, x64 | Apple silicon | Python 3.10–3.14 |
| **Built-in browser, other programs, desktop pet** | Yes | No | No |
| **Reminders and scheduled tasks** | While Mibo runs, including in the background | While the Mibo window is open | While the Mibo window is open |
| **Reading dynamic pages and viewing documents** | Edge (preinstalled) | Edge, Chrome or Chromium | Edge, Chrome or Chromium |
| **Model** | An OpenAI-compatible provider and its API key, or a local model server | Same | Same |

## Disclaimer

Mibo is software you run on your own computer, provided "as is" without warranty of any kind; the authors are not liable for any loss arising from its use. The model provider you choose receives what Mibo sends it under that provider's terms. Sites and programs Mibo acts in keep their own terms, and your accounts remain your responsibility. Skills, MCP servers and recommended items come from third parties; Mibo does not verify or endorse them. This is not legal advice.

## License

[Apache License 2.0](LICENSE). Third-party code keeps its own license ([NOTICE](NOTICE)); character portraits are CC BY-NC-SA 4.0 ([details](mibo/static/characters/LICENSE.md)). Changes are listed in the [changelog](CHANGELOG.md).
