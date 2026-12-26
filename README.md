<p align="center"><sub><b>English</b> · <a href="https://github.com/wangkant/mibo/blob/main/README.zh-CN.md">简体中文</a> · <a href="https://github.com/wangkant/mibo/blob/main/docs/readme/README.zh-TW.md">繁體中文</a> · <a href="https://github.com/wangkant/mibo/blob/main/docs/readme/README.ja.md">日本語</a> · <a href="https://github.com/wangkant/mibo/blob/main/docs/readme/README.ko.md">한국어</a> · <a href="https://github.com/wangkant/mibo/blob/main/docs/readme/README.es.md">Español</a> · <a href="https://github.com/wangkant/mibo/blob/main/docs/readme/README.fr.md">Français</a> · <a href="https://github.com/wangkant/mibo/blob/main/docs/readme/README.de.md">Deutsch</a> · <a href="https://github.com/wangkant/mibo/blob/main/docs/readme/README.pt-BR.md">Português</a> · <a href="https://github.com/wangkant/mibo/blob/main/docs/readme/README.ru.md">Русский</a></sub></p>

<p align="center"><img src="https://raw.githubusercontent.com/wangkant/mibo/main/mibo/static/app.png" alt="" width="80" height="80"></p>

<h1 align="center">Mibo</h1>

<p align="center"><b>An open-source personal AI agent for your computer</b></p>

<p align="center">Mibo makes documents, organizes files, researches the web and runs tasks on a schedule.<br>On Windows, it also works in your browser and other programs, and shows you where to click.</p>

<p align="center"><a href="https://github.com/wangkant/mibo/releases/latest"><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/wangkant/mibo/main/docs/readme/windows-dark.svg"><img src="https://raw.githubusercontent.com/wangkant/mibo/main/docs/readme/windows.svg" alt="Download for Windows" height="46"></picture></a>&nbsp;&nbsp;<a href="https://github.com/wangkant/mibo/releases/latest"><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/wangkant/mibo/main/docs/readme/mac-dark.svg"><img src="https://raw.githubusercontent.com/wangkant/mibo/main/docs/readme/mac.svg" alt="Download for macOS" height="46"></picture></a></p>

<p align="center"><sub>Windows 10 and 11 · macOS on Apple silicon · <a href="#run-from-source">Linux from source</a> · Free · Apache License 2.0</sub></p>

<p align="center"><picture><source media="(max-width: 640px)" srcset="https://raw.githubusercontent.com/wangkant/mibo/main/docs/readme/hero-en-phone.webp"><img src="https://raw.githubusercontent.com/wangkant/mibo/main/docs/readme/hero-en.webp" alt="The Mibo window. On the left, the request “Make a presentation from the fourth-quarter sales in Documents” and the reply with the finished file. On the right, the slides of “Sales review.pptx”: a cover, the results in figures and a chart by month." width="100%"></picture><br><sub>Mibo on Windows, with sample content</sub></p>

## Features

**Documents**<br>
Makes presentations, Word documents, workbooks and charts in a design of their own, all editable in Office. Extends your existing decks and templates. Neither Office nor Python is required.

**Files**<br>
Finds, organizes and edits files on your computer. Each reply lists its changes, which can be undone.

**Browser and desktop programs** (Windows)<br>
Fills in forms, compares pages and completes other tasks in your own browser, where you are already signed in, and in installed programs. A small bar at the top of the screen names the current step and stops the work at any time. Tested with Edge, Chrome and Firefox.

**On-screen guidance** (Windows)<br>
Shows you where to click and what to enter, with lines, arrows and short notes drawn over the window you are using. Each step waits for you, and Mibo takes over the rest when you ask.

<p align="center"><img src="https://raw.githubusercontent.com/wangkant/mibo/main/docs/readme/works-en.webp" alt="Mibo fills in a library's form for a meeting room in the browser. The bar at the top reads “Filling in the form” and has a stop button." width="410"> <img src="https://raw.githubusercontent.com/wangkant/mibo/main/docs/readme/shows-en.webp" alt="Mibo shows how to renew library books: a circle drawn round the button “Renew all” with the note “Renews all three at once”. The bar at the top offers “Do it for me”." width="410"></p>

**Web research**<br>
Searches the web, reads pages and documents, and answers with links to the sources. No search account is required.

**Scheduled tasks**<br>
Runs tasks at the times you set, monitors web pages, prices and folders for changes, and delivers the results in the chat or to your phone.

<p align="center"><img src="https://raw.githubusercontent.com/wangkant/mibo/main/docs/readme/files-en.webp" alt="A Downloads folder sorted by type: eleven files moved, each listed, with the option “Undo”" width="410"> <img src="https://raw.githubusercontent.com/wangkant/mibo/main/docs/readme/schedule-en.webp" alt="A daily news summary: the scheduled task as created, and its first result the next morning with links to the sources" width="410"></p>

**Quick access**<br>
Opens over any program with Ctrl+Alt+Space on Windows or ⌃⇧Space on a Mac.

**Memory**<br>
Retains facts and plans from your conversations for later tasks. Entries can be changed or deleted at any time.

**Skills and connectors**<br>
Adds capabilities through `SKILL.md` skills, and access to mail, calendars, notes and other services through MCP connectors.

**Agents and characters**<br>
Supports multiple agents, each with its own instructions and conversations. Further characters can be added as packs or made with the [character design kit](https://github.com/wangkant/mibo/blob/main/docs/character-kit/README.md).

## Security and privacy

- **Local storage:** Conversations, memory and sign-ins are stored on your computer. No Mibo account is required.
- **Data transfer:** The content needed for a reply is sent to the model provider you choose. With a local model, it stays on your computer. [Data and network](https://github.com/wangkant/mibo/blob/main/.github/SECURITY.md)
- **Action review:** Actions that only read or can be undone run directly. Other actions are first evaluated in a separate review, which receives your request and the action, but not the full pages and files that were read.
- **Confirmation:** Payments, permanent deletions, changes to account security, granting access, sharing personal data and legally binding submissions require your confirmation every time.
- **Credentials:** Mibo does not enter passwords, verification codes or payment details. You complete these steps yourself.
- **Undo:** File changes can be undone for up to 30 days. Files that cannot be restored are listed.

Reviews are performed by the model you choose and may contain errors. In your browser, Mibo can use every account you are signed in to, and it cannot see what a page sends in the background. Verify the results of important tasks. [Permissions and review rules](https://github.com/wangkant/mibo/blob/main/docs/RULES.md)

## Models and cost

Mibo is free of charge. Model usage is subject to the terms and prices of the provider you choose.

| Connection | Cost and requirements |
|---|---|
| **API key** | Billed by the provider; a monthly limit can be set in Mibo. The app lists 16 providers by name and accepts any other OpenAI-compatible address. Gemini, Groq, OpenRouter and Zhipu GLM include a free allowance. |
| **Account sign-in** at OpenAI or OpenRouter | OpenAI: requires ChatGPT Go, Plus, Pro or Business; usage counts toward the plan's limits. OpenRouter: free models, with 50 requests per day. A task may use several requests, and some providers retain the data they receive. |
| **Local model** in LM Studio or Ollama | Free. Requires a context length of 32,000 or more. |

A model that supports tool calling is required for all features except conversation and web search.

## Installation

1. Download the [latest release](https://github.com/wangkant/mibo/releases/latest) and open it.
   - **Windows**<br>
     The installer is not code-signed: if SmartScreen stops it, choose **More info**, then **Run anyway**.
   - **macOS**<br>
     Drag `mibo.app` to Applications. The app is not notarized: on the first open, choose **Open Anyway** in System Settings › Privacy & Security.
2. Connect a model on the first screen.
3. Enter a task, for example `Sort my Downloads folder by type`.

Releases are [built from this repository by GitHub Actions](https://github.com/wangkant/mibo/actions/workflows/release.yml). New versions are offered in the app. Your data is stored in the folder `mibo` in your user folder. Uninstalling keeps it unless you choose to delete it.

### System requirements

| Platform | Requirements | Browser and desktop programs, on-screen guidance |
|---|---|---|
| **Windows** | Windows 10 or 11, x64. No administrator rights needed. | Supported |
| **macOS** | Apple silicon | Not supported |
| **Linux** | Python 3.10–3.14, [run from source](#run-from-source) | Not supported |

Scheduled tasks run while Mibo is running. A missed task is run once Mibo is available again.

### Run from source

<details>
<summary>Instructions for Linux and macOS</summary>

<br>

On Debian and Ubuntu, first install the required system packages:

```bash
sudo apt install git python3-venv libegl1 libnss3 \
  libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 libxkbcommon-x11-0
```

Then install and start Mibo:

```bash
git clone https://github.com/wangkant/mibo
cd mibo
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e ".[app,web]"
mibo
```

</details>

## Documentation

[Changelog](https://github.com/wangkant/mibo/blob/main/CHANGELOG.md) · [Permissions and review rules](https://github.com/wangkant/mibo/blob/main/docs/RULES.md) · [Security policy and data flows](https://github.com/wangkant/mibo/blob/main/.github/SECURITY.md)

## Contributing

Report problems and suggest features in [Issues](https://github.com/wangkant/mibo/issues). For development setup and tests, see the [contributing guide](https://github.com/wangkant/mibo/blob/main/.github/CONTRIBUTING.md). Report security vulnerabilities privately, as described in the [security policy](https://github.com/wangkant/mibo/blob/main/.github/SECURITY.md).

## License

Copyright Qiankang (Kant) Wang. Mibo is licensed under the [Apache License 2.0](https://github.com/wangkant/mibo/blob/main/LICENSE). Third-party components retain [their own licenses](https://github.com/wangkant/mibo/blob/main/NOTICE), and the artwork of the character packs is licensed under [CC BY-NC-SA 4.0](https://github.com/wangkant/mibo/blob/main/data/characters/README.md). Mibo is provided “as is”, without warranty of any kind. It is an independent project and is not affiliated with the companies named on this page.

<a href="https://github.com/wangkant/mibo/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/wangkant/mibo/ci.yml?branch=main&style=flat-square&label=CI" alt="CI"></a> <a href="https://github.com/wangkant/mibo/releases/latest"><img src="https://img.shields.io/github/v/release/wangkant/mibo?style=flat-square&label=Release" alt="Release"></a>
