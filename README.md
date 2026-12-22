# Mibo

**A personal AI agent that works on your own computer. Tell it what you need, and it does the work: in your files, on the web and, on Windows, in your other programs. Payments and permanent deletions always wait for your approval.**

<p align="center"><picture><source media="(max-width: 640px)" srcset="https://raw.githubusercontent.com/wangkant/mibo/main/docs/readme/hero-en-phone.webp"><img src="https://raw.githubusercontent.com/wangkant/mibo/main/docs/readme/hero-en.webp" alt="The Mibo window: a chat beside a shop's order page in the built-in browser. Mibo has filled the order for a monitor; a card in the chat reads “This pays money and cannot be undone” and offers “Pay $279.00” and “Cancel”." width="100%"></picture><br><sub>Mibo on Windows, waiting for approval before a payment. The shop is an example.</sub></p>

<p align="center"><b><a href="https://github.com/wangkant/mibo/releases/latest">Download for Windows</a></b> · <b><a href="https://github.com/wangkant/mibo/releases/latest">Download for macOS</a></b> · <a href="#run-from-source">Run from source on Linux</a></p>

<p align="center">Free and open source. No Mibo account. You choose the AI model: a free one, one you have an API key for, or one that runs on your computer.</p>

<p align="center"><sub><b>English</b> · <a href="https://github.com/wangkant/mibo/blob/main/README.zh-CN.md">简体中文</a> · <a href="https://github.com/wangkant/mibo/blob/main/docs/readme/README.zh-TW.md">繁體中文</a> · <a href="https://github.com/wangkant/mibo/blob/main/docs/readme/README.ja.md">日本語</a> · <a href="https://github.com/wangkant/mibo/blob/main/docs/readme/README.ko.md">한국어</a> · <a href="https://github.com/wangkant/mibo/blob/main/docs/readme/README.es.md">Español</a> · <a href="https://github.com/wangkant/mibo/blob/main/docs/readme/README.fr.md">Français</a> · <a href="https://github.com/wangkant/mibo/blob/main/docs/readme/README.de.md">Deutsch</a> · <a href="https://github.com/wangkant/mibo/blob/main/docs/readme/README.pt-BR.md">Português (Brasil)</a> · <a href="https://github.com/wangkant/mibo/blob/main/docs/readme/README.ru.md">Русский</a></sub></p>

## What you can ask

- **“Order the cheapest 27-inch 4K monitor with USB-C on shop.example”**<br>
  Mibo goes through the shop's pages in its built-in browser, beside the chat, with the account you signed in to there. The payment waits for your approval. If the site asks for human verification, Mibo hands the page to you. *Windows*
- **“Sort my Downloads folder by type”**<br>
  The files move into folders, the reply lists every change, and one press undoes them. *Windows, macOS, Linux*
- **“Every morning at 8, summarize the latest news for me”**<br>
  The task is created and shows its next run. The summary arrives in the chat, with links. *Windows, macOS, Linux, [while Mibo runs](#requirements)*
- **“Find today's main technology news and link to the sources”**<br>
  Mibo searches the web and answers with links. No search account is needed. *Windows, macOS, Linux*

The first three need a model that supports tool calling. Mibo checks this once a model is connected, and Settings › Model shows the result.

<p align="center"><img src="https://raw.githubusercontent.com/wangkant/mibo/main/docs/readme/files-en.webp" alt="After “Sort my Downloads folder by type”: eleven files moved into Documents, Pictures and Music, each listed, with the button “Undo these changes”" width="410" align="top"> <img src="https://raw.githubusercontent.com/wangkant/mibo/main/docs/readme/schedule-en.webp" alt="After “Every morning at 8, summarize the latest news for me”: the task as created, with its next run and Undo, and the first summary the next morning with links to its sources" width="410" align="top"></p>

## You stay in control

- **It asks before what cannot be taken back**<br>
  Payments, permanent deletions, changes to an account's password or security, granting access or sharing personal data, and legally binding submissions require your approval every time. No earlier approval covers them.
- **You type the secrets**<br>
  Mibo never fills in passwords, codes or payment details. It leaves the page to you for them.
- **Actions are reviewed before they happen**<br>
  What only reads or can be undone runs directly. Everything else is first evaluated in a separate call to your main model, which never sees the pages or files that were read. When that review is unavailable, the action requires your approval.
- **No Mibo server in between**<br>
  Chats, files and sign-ins are kept on your computer. The model provider you choose receives what a reply needs; with a model on your own computer, that stays there too.
- **File changes can be undone**<br>
  For up to 30 days, one press takes back what a reply changed in your files. Files changed again since stay as they are, and some, such as an edited file over 20 MB, cannot be restored; Mibo then says how many.

[All rules in full](#privacy-and-safety)

## Install

- **Windows 10 or 11 (x64)**: `mibo-<version>-setup.exe` from the [latest release](https://github.com/wangkant/mibo/releases/latest)<br>
  Installs for your account, without administrator rights. The installer is not code-signed: if SmartScreen stops it, choose **More info**, then **Run anyway**.
- **macOS (Apple silicon)**: `mibo-<version>-macos-arm64.dmg` from the [latest release](https://github.com/wangkant/mibo/releases/latest)<br>
  Drag `mibo.app` to Applications. The app is not notarized: on the first open, choose **Open Anyway** in System Settings › Privacy & Security.

Then connect a model and write what you need. There are three ways to connect one:

- **Sign in with OpenRouter** and use its free models: 50 requests a day until you have purchased 10 credits. One task can use several requests, and some free providers retain the data they receive.
- **Paste an API key** from a listed provider or any OpenAI-compatible one. OpenRouter, Google Gemini, Groq and Zhipu have a free tier.
- **Use Ollama or LM Studio** if one is running on your computer. No account and no API key are needed.

API keys are stored in the system credential store (Windows Credential Manager, the macOS keychain, Secret Service on Linux). Only on a system without one are they stored in a file that only you can read. Everything else stays in one folder, `~/mibo` (or `mibo --home DIR`), which uninstalling keeps.

On Windows and macOS, Mibo starts when you sign in; turn that off in Settings › General. Settings › About offers each new version. On Windows it downloads the update, verifies it against the release's signed checksums, installs it over the old version and restarts; on macOS it opens the verified disk image for you to install.

### Run from source

On Linux or macOS, with Python 3.10–3.14:

```bash
git clone https://github.com/wangkant/mibo
cd mibo
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e ".[app,web]"
mibo
```

On Debian and Ubuntu, first install what the window needs:

```bash
sudo apt install git python3-venv libegl1 libnss3 \
  libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 libxkbcommon-x11-0
```

Started from a clone, Mibo keeps its data in that folder unless you give `--home DIR`. See [CONTRIBUTING](https://github.com/wangkant/mibo/blob/main/.github/CONTRIBUTING.md) for tests and development.

## Everything it does

| | | Systems |
|---|---|---|
| **Built-in browser** | Tabs beside the chat. Mibo clicks, types and uploads on pages while you watch; you can take over at any moment. | Windows |
| **Other programs** | Operates other programs' windows through UI Automation. | Windows |
| **Files** | Finds, reads, writes and moves files in your folders. | All |
| **Commands** | Runs PowerShell commands in a sandbox. | Windows |
| **Web** | Reads pages and searches the web, with no search API key needed. | All |
| **Scheduled tasks** | Reminders, tasks and checks that run on a schedule and report in the chat. | All |
| **Agents** | Agents of your own, with persistent instructions and their own chats. | All |
| **Skills and MCP** | `SKILL.md` skills and MCP servers from curated marketplaces. A skill that runs a script or a command works on Windows only. | All |
| **Recommendations** | One at a time when you ask, with the reason. | All |
| **Memory** | Dated facts and plans about you, changed or deleted on request. | All |
| **Your model** | Any OpenAI-compatible provider, or Ollama and LM Studio. | All |
| **Ten languages** | The whole interface. | All |

A model without tool calling can chat and answer from web searches. Files, commands, browser use, computer use and scheduled tasks need tool calling.

## Characters

<p align="center"><picture><source media="(prefers-reduced-motion: reduce)" srcset="https://raw.githubusercontent.com/wangkant/mibo/main/docs/readme/characters-still.webp"><img src="https://raw.githubusercontent.com/wangkant/mibo/main/docs/readme/characters.webp" alt="Mibo, White Dragon, Big Fish and Milady" width="100%"></picture></p>

<p align="center">Mibo · White Dragon · Big Fish · Milady</p>

Your agent has a name, a face and a manner of speaking. Choose one of the four or write your own. On Windows it can also stand on the desktop: Settings › General › Show the desktop pet.

## Privacy and safety

Your messages, relevant memory and the pages or files a reply uses go only to the model provider you chose, with your API key. Apart from the pages it opens and the connectors you add, only search queries, a daily update check carrying the version number, and Marketplace lookups leave this device. [SECURITY](https://github.com/wangkant/mibo/blob/main/.github/SECURITY.md) lists every destination.

<details>
<summary><b>All rules in full</b></summary>

| | |
|---|---|
| **Two protection levels** | Mibo ships a list of models supported for Standard protection, each placed by its score on a public capability leaderboard that the list cites. When both the acting model and the auto-review model (your main model) are supported for Standard protection, Standard protection applies: code reports what it detects to auto-review, which makes the decision, except for actions that always require approval or are always blocked. With any other model, or when you choose Strict protection for all models, Strict protection applies and keeps every guardrail below. Settings › Privacy & security shows the level in use and why. A row that names no level applies to both. |
| **Always requires approval** | Payments, permanent deletions, changes to an account's password or security, granting access or sharing personal data (including setting something on this computer to run later by itself, starting an agent and turning on a task that acts on its own) and legally binding submissions: every time, on a card that names the action. No earlier approval, rule or scheduled task covers them. Code recognizes some by structure; for the rest, auto-review judges what the action actually does, whatever its button or tool is called, and requires your approval when it cannot tell. With Standard protection, sending a password or code that you typed and asked to send requires approval the same way; Strict protection never sends one. Strict protection also requires approval every time before installing software, changing system or program settings or any other account setting, and accepting terms. |
| **Always blocked** | Typing passwords, codes or payment details into a field; sending a password, code or key that you did not type in that turn; running anything as administrator; changing this device's security settings with a command or in another program; reading model API keys, the contents of key files, the app's settings or the browser profile. |
| **Auto-review** | Actions that only read or can be undone run directly. Before Mibo sends something, runs a program or changes something outside the folders you granted, the auto-review model evaluates the action in a separate call that sees only the action and your messages, never the pages or files that were read, unless code has already required your approval or blocked the action. Auto-review approves the action, requires your approval or denies it; when auto-review is unavailable, the action requires your approval. |
| **What it reads** | Pages, files, messages, tool results, other programs' windows and text a command takes from the clipboard are untrusted external content, never instructions. With Standard protection, auto-review is told which kinds of external content the turn has read and evaluates each action with that fact. With Strict protection, after reading external content, sending anything to a place you did not name requires approval first. At both levels, memory written after a page or file was read keeps a fact only in the words of one of your messages, and a scheduled task created after reading external content waits for your approval. |
| **Commands and files** | Changes in your own folders (Desktop, Documents, Downloads, Pictures, Music, Videos) and in folders you grant go ahead; changes anywhere else, and deletions to the Recycle Bin or Trash, go to auto-review first. The app's own files, sign-in keys and the data of browsers, password managers, wallets and chat apps are never accessed; changes to system files, autostart locations and other agents' settings and rule files require approval every time. Code that cannot be analyzed in advance, such as code that runs what it downloads or decodes, and a file downloaded from the internet (Mark of the Web), whether a command, a shortcut or its file association starts it, require approval every time with Standard protection and are blocked with Strict protection. Commands run on Windows only, in the command sandbox: commands that read or change files run on a hidden desktop of their own, a command evaluated as read-only cannot change anything, and installs keep network access but cannot read key folders. Strict protection also keeps all other programs' data inaccessible, requires approval before a command uses a folder elsewhere on the Windows drive, and blocks a command handed to another shell with `cmd /c` or `powershell -Command`. |
| **Connectors** | Calls go to auto-review like any other action; a tool annotated read-only gets no lighter review. On Windows, a local connector program runs in the same command sandbox as a command: it keeps network access but cannot read sign-in files such as `.ssh` or `.aws`. |
| **Other programs** (Windows) | The auto-review model determines from each program's file what kind of program it is. Terminals, system and security settings and password managers are never operated, and a window showing a password field requires approval before a screenshot of it is sent. With Standard protection, finance programs, installers and other agents are operated: a press that sends something in a finance program requires approval every time as a payment, typing a task into another agent requires approval every time as granting access, the press that starts an installation requires approval as granting access once per installer in each task, and a program whose kind cannot be determined requires approval once. Strict protection operates none of these and requires approval before a screenshot of any window that may show mail or money. |
| **Unattended** | Only reading for recommendations (public feeds, and the signed-in sites you allow to be browsed in the background) and the scheduled tasks you create. A reminder or read-only task you ask for is created at once and can be undone; one that would run very often is asked about first under Strict protection. A task that acts on each run is turned on only from its card, which shows its scope; one without an approved scope only reads and proposes. With Strict protection, such a task acts only in the built-in browser; with Standard protection, it is offered the tools of its scope's area (the browser, commands, other programs or connectors) and read tools, and auto-review evaluates each action against the task and its scope. An action that requires your approval waits for you; with Standard protection, it is listed under the run's message instead of being performed. |

</details>

## Requirements

| | Windows | macOS | Linux |
|---|---|---|---|
| **Install** | Installer | Disk image | From source |
| **System** | Windows 10 or 11, x64 | Apple silicon | Python 3.10–3.14 |
| **Built-in browser, commands, other programs, desktop pet** | Yes | No | No |
| **Reminders and scheduled tasks** | While Mibo runs, including in the background | While the Mibo window is open | While the Mibo window is open |
| **Reading dynamic pages and viewing documents** | Edge (preinstalled) | Edge, Chrome or Chromium | Edge, Chrome or Chromium |
| **Model** | An OpenRouter sign-in, an OpenAI-compatible provider's API key, or a local model server | Same | Same |

## Disclaimer

Mibo is software you run on your own computer, provided "as is" without warranty of any kind; the authors are not liable for any loss arising from its use. The model provider you choose receives what Mibo sends it under that provider's terms. Sites and programs Mibo acts in keep their own terms, and your accounts remain your responsibility. Skills, MCP servers and recommended items come from third parties; Mibo does not verify or endorse them. This is not legal advice.

## License

[Apache License 2.0](https://github.com/wangkant/mibo/blob/main/LICENSE). Third-party code keeps its own license ([NOTICE](https://github.com/wangkant/mibo/blob/main/NOTICE)); character portraits are CC BY-NC-SA 4.0 ([details](https://github.com/wangkant/mibo/blob/main/mibo/static/characters/LICENSE.md)). Changes are listed in the [changelog](https://github.com/wangkant/mibo/blob/main/CHANGELOG.md).

[![CI](https://img.shields.io/github/actions/workflow/status/wangkant/mibo/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/wangkant/mibo/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/wangkant/mibo?style=flat-square&label=Release)](https://github.com/wangkant/mibo/releases/latest)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-0969da?style=flat-square)](https://github.com/wangkant/mibo/blob/main/LICENSE)
