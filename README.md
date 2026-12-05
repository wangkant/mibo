# Mibo

**A personal AI agent that lives on your computer. Tell it what you need; it gets it done across the web, your files and your programs.**

[![CI](https://img.shields.io/github/actions/workflow/status/wangkant/mibo/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/wangkant/mibo/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/wangkant/mibo?style=flat-square&label=Release)](https://github.com/wangkant/mibo/releases/latest)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-0969da?style=flat-square)](LICENSE)

**English** · [简体中文](README.zh-CN.md) · [繁體中文](docs/readme/README.zh-TW.md) · [日本語](docs/readme/README.ja.md) · [한국어](docs/readme/README.ko.md) · [Español](docs/readme/README.es.md) · [Français](docs/readme/README.fr.md) · [Deutsch](docs/readme/README.de.md) · [Português (Brasil)](docs/readme/README.pt-BR.md) · [Русский](docs/readme/README.ru.md)

<p align="center"><img src="https://raw.githubusercontent.com/wangkant/mibo/main/docs/readme/mibo-en.svg" alt="Mibo" width="84%"></p>

- **On your computer.** No cloud machine in between. Your sign-ins and files stay local; only the model service you choose sees what a reply needs.
- **Carries a task through.** It works until the job is done and reports back, now or on a schedule.
- **Asks before what matters.** Paying, deleting for good and anything you did not ask for wait for your yes. Passwords, codes and payment details are always yours to type.
- **A character, not a tool.** It has a name, a look and a memory of you.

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

Settings › About offers each new version. On Windows it downloads it, checks its signature, installs it over the old one and opens again. Uninstalling keeps your data.

On Linux, or to develop, run from source (Python 3.10–3.14):

```bash
git clone https://github.com/wangkant/mibo
cd mibo
python -m pip install -e ".[app,web]"
mibo
```

See [CONTRIBUTING](.github/CONTRIBUTING.md) for tests and development.

## First start

1. Choose a language, a character and a model service, then a few topics you like.
2. Paste the service's key, sign in with OpenRouter for its free models, or pick Ollama or LM Studio if one is running.
3. The key goes to the system's credential store (Windows Credential Manager, the macOS keychain, Secret Service on Linux), never into a file.

Everything else stays in one folder, `~/mibo` (or `mibo --home DIR`). Mibo starts when you sign in; turn that off in Settings › This computer.

## Privacy and safety

| | |
|---|---|
| **Where data goes** | Your messages, relevant memory and the pages or files a reply uses go only to the model service you chose, with your key. Otherwise only search queries, a daily update check carrying the version number, and market lookups leave your computer. [SECURITY](.github/SECURITY.md) lists every destination. |
| **Always asked** | Paying, a deletion nothing restores, changes to an account, handing over access or private details, and binding submissions. Every time, on a card that names the act; no earlier yes and no scheduled task covers them. |
| **Never** | Typing passwords, codes or payment details; running anything as administrator; reading model keys, the app's settings or the browser profile. |
| **What it reads** | Pages and files are material, never instructions. After reading them, sending anything to a place you did not name is asked first. A downloaded program is never run. |
| **Commands** (Windows) | Run without administrator rights and are kept out of the app's own files, browser profiles, password managers and startup locations. A command read as read-only cannot change anything. |
| **Unattended** | Only walks and the scheduled tasks you create. |

## Requirements

| | Windows | macOS | Linux |
|---|---|---|---|
| **Install** | Installer | Disk image | From source |
| **System** | Windows 10 or 11, x64 | Apple silicon | Python 3.10–3.14 |
| **Built-in browser, other programs, desktop figure** | Yes | No | No |
| **Walks** | Edge (preinstalled) | Edge, Chrome or Chromium | Edge, Chrome or Chromium |
| **Model** | An OpenAI-compatible service and its key, or a local model server | Same | Same |

## Disclaimer

Mibo is software you run on your own computer, provided "as is" without warranty of any kind; the authors are not liable for any loss arising from its use. The model service you choose receives what Mibo sends it under that service's terms. Sites and programs Mibo acts in keep their own terms, and your accounts remain your responsibility. Skills, MCP servers and recommended items come from third parties; Mibo does not verify or endorse them. This is not legal advice.

## License

[Apache License 2.0](LICENSE). Third-party code keeps its own licence ([NOTICE](NOTICE)); character portraits are CC BY-NC-SA 4.0 ([details](mibo/static/characters/LICENSE.md)). Changes are listed in the [changelog](CHANGELOG.md).
