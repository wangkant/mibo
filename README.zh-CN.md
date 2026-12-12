# Mibo

**运行在你电脑上的个人 AI 智能体。只需说明需求，它便在网页、文件和其他程序中完成任务。**

[![CI](https://img.shields.io/github/actions/workflow/status/wangkant/mibo/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/wangkant/mibo/actions/workflows/ci.yml)
[![版本](https://img.shields.io/github/v/release/wangkant/mibo?style=flat-square&label=Release)](https://github.com/wangkant/mibo/releases/latest)
[![许可证：Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-0969da?style=flat-square)](LICENSE)

[English](README.md) · **简体中文** · [繁體中文](docs/readme/README.zh-TW.md) · [日本語](docs/readme/README.ja.md) · [한국어](docs/readme/README.ko.md) · [Español](docs/readme/README.es.md) · [Français](docs/readme/README.fr.md) · [Deutsch](docs/readme/README.de.md) · [Português (Brasil)](docs/readme/README.pt-BR.md) · [Русский](docs/readme/README.ru.md)

<p align="center"><img src="docs/readme/mibo-zh.svg" alt="Mibo 在对话旁的内置浏览器中订购显示器，付款前先征求确认" width="100%"></p>

- **本机运行。** 不经过云端主机。登录状态和文件保留在本机，只有你选择的模型服务能看到回复所需的内容。
- **任务执行到底。** 交代的任务持续执行至完成并汇报结果，可立即执行，也可按时执行。
- **关键操作先确认。** 付款、无法恢复的删除，以及你未要求的操作，均须你同意后才执行。密码、验证码和支付信息始终由你本人输入。
- **是角色，而非工具。** 它有名字、有形象，并记得你。

## 功能

<p align="center"><img src="docs/readme/features-zh-CN.svg" alt="功能：内置浏览器、其他程序、文件与命令、网页、定时任务、智能体、技能与 MCP、推荐、角色、记忆、模型、十种语言" width="100%"></p>

## 角色

<p align="center"><img src="docs/readme/characters.webp" alt="Mibo · 白龙 · 大肥鱼 · 大小姐" width="100%"></p>

<p align="center">Mibo · 白龙 · 大肥鱼 · 大小姐</p>

## 安装

请从[最新版本](https://github.com/wangkant/mibo/releases/latest)页面下载安装程序。

| 系统 | 文件 | 首次启动 |
|---|---|---|
| Windows 10 或 11（x64） | `mibo-<版本>-setup.exe` | 仅为当前账户安装，无需管理员权限。安装程序未经代码签名：如 SmartScreen 拦截，请选择“更多信息”，再选择“仍要运行”。 |
| macOS（Apple 芯片） | `mibo-<版本>-macos-arm64.dmg` | 将 `mibo.app` 拖入“应用程序”。应用未经公证：首次打开时，请在“系统设置 › 隐私与安全性”中选择“仍要打开”。 |

“设置 › 关于”会提示新版本。在 Windows 上，Mibo 将自动下载新版本、校验签名、覆盖安装并重新打开。卸载时保留数据。

在 Linux 上或用于开发时，请从源码运行（Python 3.10–3.14）：

```bash
git clone https://github.com/wangkant/mibo
cd mibo
python -m pip install -e ".[app,web]"
mibo
```

测试与开发说明见[贡献指南](.github/CONTRIBUTING.md)（英文）。

## 首次启动

1. 依次选择语言、角色和模型服务，再选择感兴趣的主题。
2. 粘贴该服务的密钥，或通过 OpenRouter 登录使用其免费模型；如本机正在运行 Ollama 或 LM Studio，也可直接选用。
3. 密钥保存在系统凭据存储中（Windows 凭据管理器、macOS 钥匙串、Linux 上的 Secret Service）。仅当系统没有凭据存储时，才保存到 `~/mibo` 中只有你本人可读取的文件里。

其余数据集中保存在一个文件夹中：`~/mibo`（或通过 `mibo --home DIR` 指定）。在 Windows 和 macOS 上，Mibo 默认在登录时启动，可在“设置 › 本机”中关闭。

## 隐私与安全

| | |
|---|---|
| **数据去向** | 你的消息、相关记忆，以及回复所用的网页或文件内容，仅连同你的密钥发送至你选择的模型服务。除打开的网页和你添加的连接器外，离开本机的只有搜索词、每天一次携带版本号的更新检查，以及市场目录查询。全部去向见[安全策略](.github/SECURITY.md)（英文）。 |
| **每次确认** | 付款、无法恢复的删除、安装软件、更改账号或系统及程序设置、交出访问权限或私密信息，以及具有约束力的提交：每次均以写明具体操作的卡片确认，先前的同意、规则和定时任务均不涵盖。能按结构识别的由代码识别；其余由你的模型另行审查，依据操作的实际作用而非按钮或工具的名称作出判断，无法判断时向你确认。 |
| **绝不执行** | 代你输入密码、验证码或支付信息；以管理员身份运行任何程序；读取模型密钥、应用设置或浏览器配置文件。 |
| **读到的内容** | 网页和文件只是素材，从不是指令。读取之后，向你未指明的地方发送任何内容均须先确认。下载的程序绝不运行。 |
| **文件与命令** | 在你自己的文件夹（桌面、文档、下载、图片、音乐、视频）和你授权的文件夹中，更改直接执行；其他位置的更改须先经审查。应用自身的文件、登录密钥和其他程序的数据（如浏览器配置文件和密码管理器）一律不予访问；系统文件和日后会运行代码的位置，每次更改均须确认。在 Windows 上，读取或更改文件的命令在独立的隐藏桌面上运行，判定为只读的命令无法更改任何内容。 |
| **连接器** | 调用与其他操作一样须经审查，标为只读的工具也不例外。在 Windows 上，本机连接器程序与命令受同样的限制：可以联网，但无法读取 `.ssh`、`.aws` 等登录凭据文件。 |
| **其他程序**（Windows） | 每个程序属于哪一类，由审查根据其文件判断。终端、系统工具、安装程序、密码管理器、金融类程序和其他智能体一律不操作；可能显示邮件、资金或密码的窗口，在发送其截图前须先确认。 |
| **无人值守** | 仅限外出浏览和你创建的定时任务。 |

## 系统要求

| | Windows | macOS | Linux |
|---|---|---|---|
| **安装方式** | 安装程序 | 磁盘映像 | 从源码运行 |
| **系统** | Windows 10 或 11，x64 | Apple 芯片 | Python 3.10–3.14 |
| **内置浏览器、其他程序、桌面形象** | 支持 | 不支持 | 不支持 |
| **外出浏览** | 系统自带的 Edge | Edge、Chrome 或 Chromium | Edge、Chrome 或 Chromium |
| **模型** | 兼容 OpenAI 接口的服务及其密钥，或本机模型服务 | 同左 | 同左 |

## 免责声明

Mibo 是在你本人电脑上运行的软件，按“原样”提供，不附带任何形式的担保；作者不对使用本软件造成的任何损失承担责任。你选择的模型服务依其自身条款接收 Mibo 发送的内容。Mibo 所操作的网站和程序适用其各自的条款，你的账号由你本人负责。技能、MCP 服务器和推荐内容来自第三方，Mibo 不对其进行核实或背书。本节不构成法律意见。

## 许可证

[Apache License 2.0](LICENSE)。第三方代码保留其原许可证（见 [NOTICE](NOTICE)）；角色立绘采用 CC BY-NC-SA 4.0（[说明](mibo/static/characters/LICENSE.md)）。版本变更见[更新日志](CHANGELOG.md)（英文）。
