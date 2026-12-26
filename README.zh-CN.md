<p align="center"><sub><a href="README.md">English</a> · <b>简体中文</b> · <a href="docs/readme/README.zh-TW.md">繁體中文</a> · <a href="docs/readme/README.ja.md">日本語</a> · <a href="docs/readme/README.ko.md">한국어</a> · <a href="docs/readme/README.es.md">Español</a> · <a href="docs/readme/README.fr.md">Français</a> · <a href="docs/readme/README.de.md">Deutsch</a> · <a href="docs/readme/README.pt-BR.md">Português</a> · <a href="docs/readme/README.ru.md">Русский</a></sub></p>

<p align="center"><img src="mibo/static/app.png" alt="" width="80" height="80"></p>

<h1 align="center">Mibo</h1>

<p align="center"><b>运行在个人电脑上的开源 AI 智能体</b></p>

<p align="center">制作文档，整理文件，检索网页，按时执行任务。<br>在 Windows 上，还可在你的浏览器和其他程序中操作，并在屏幕上指出操作位置。</p>

<p align="center"><a href="https://github.com/wangkant/mibo/releases/latest"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/windows-dark.svg"><img src="docs/readme/windows.svg" alt="下载 Windows 版" height="46"></picture></a>&nbsp;&nbsp;<a href="https://github.com/wangkant/mibo/releases/latest"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/mac-dark.svg"><img src="docs/readme/mac.svg" alt="下载 macOS 版" height="46"></picture></a></p>

<p align="center"><sub>Windows 10 / 11 · macOS（Apple 芯片） · <a href="#从源码运行">Linux（从源码运行）</a> · 免费 · Apache 2.0 许可证</sub></p>

<p align="center"><picture><source media="(max-width: 640px)" srcset="docs/readme/hero-zh-phone.webp"><img src="docs/readme/hero-zh.webp" alt="Mibo 主窗口。左侧为对话：用户输入“根据文档中的第四季度销售数据，制作一份演示文稿”，回复中附有制作完成的文件；右侧为“销售回顾.pptx”的幻灯片，包括封面、业绩数字和月度图表。" width="100%"></picture><br><sub>Windows 版界面，图中内容为示例</sub></p>

## 主要功能

**制作文档**<br>
制作演示文稿、Word 文档、工作簿和图表，版式按内容设计，均可在 Office 中编辑。可在现有演示文稿和模板的基础上续写。无需安装 Office 或 Python。

**整理文件**<br>
查找、整理和编辑电脑中的文件。每次回复均列出所做的改动，并支持撤销。

**浏览器与桌面程序（Windows）**<br>
在你自己的浏览器中填写表单、比较网页、完成其他任务，直接使用已有的登录状态；也可操作已安装的程序。屏幕顶部的操作条显示当前步骤，可随时停止。已在 Edge、Chrome 和 Firefox 中测试。

**屏幕指引（Windows）**<br>
在当前窗口上用线条、箭头和简短说明指出点击和填写的位置。每一步由你操作，也可随时交给 Mibo 完成。

<p align="center"><img src="docs/readme/works-zh.webp" alt="Mibo 在浏览器中填写图书馆的会议室预约表。屏幕顶部的操作条显示“填写预约表”，并提供停止按钮。" width="410"> <img src="docs/readme/shows-zh.webp" alt="Mibo 指出续借图书的位置：圈出“全部续借”按钮，并注明“三本一次续借”。屏幕顶部的操作条提供“代我完成”。" width="410"></p>

**网页检索**<br>
搜索网页，阅读网页和文档，回答附有来源链接。无需注册搜索服务。

**定时任务**<br>
按设定的时间执行任务，监测网页、价格和文件夹的变化，并将结果发送到对话或手机。

<p align="center"><img src="docs/readme/files-zh.webp" alt="按类型整理下载文件夹：11 个文件的移动逐项列出，并提供“撤销”选项" width="410"> <img src="docs/readme/schedule-zh.webp" alt="每日要闻汇总：已创建的定时任务，以及次日早上附有来源链接的首次结果" width="410"></p>

**快捷唤起**<br>
在任意程序中按 Ctrl+Alt+Space（Windows）或 ⌃⇧Space（Mac）即可打开。

**记忆**<br>
保存对话中的重要信息和计划，供后续任务使用。可随时修改或删除。

**技能与连接器**<br>
通过 `SKILL.md` 技能扩展功能，通过 MCP 连接器接入邮件、日历、笔记等服务。

**智能体与角色**<br>
支持创建多个智能体，分别设置指令并保留独立的对话。可添加其他角色的拓展包，也可用[角色设计工具包](docs/character-kit/README.md)（英文）自行制作。

## 安全与隐私

- **本地存储**：对话、记忆和登录信息保存在你的电脑上，无需注册 Mibo 账号。
- **数据传输**：生成回复所需的内容将发送至你选择的模型服务商；使用本地模型时，这些内容不会离开你的电脑。[数据与网络说明](.github/SECURITY.md)（英文）
- **操作审查**：仅读取数据或可以撤销的操作直接执行，其他操作须先通过独立审查。审查过程接收你的要求和具体操作，不接收所读网页和文件的全文。
- **操作确认**：付款、永久删除、更改账号安全设置、授予访问权限、提供个人信息，以及提交具有法律约束力的内容，每次均需你确认。
- **敏感信息**：Mibo 不会填写密码、验证码和支付信息，相关步骤由你完成。
- **撤销改动**：文件改动最长可在 30 天内撤销，无法恢复的文件会逐一列出。

操作审查由你选择的模型完成，结果可能存在错误。在你的浏览器中，Mibo 可使用所有已登录的账号，但无法看到网页在后台发送的内容。请核对重要任务的执行结果。[权限与审查规则](docs/readme/RULES.zh-CN.md)

## 模型与费用

Mibo 免费提供。模型由你选择，使用费用以相应服务商的规定为准。

| 连接方式 | 费用与要求 |
|---|---|
| **API 密钥** | 由服务商计费，可在 Mibo 中设置每月上限。应用按名称列出 16 家服务商，也可填写其他兼容 OpenAI 的地址。其中 Gemini、Groq、OpenRouter 和智谱 GLM 提供免费额度。 |
| **账号登录**（OpenAI、OpenRouter） | OpenAI：需订阅 ChatGPT Go、Plus、Pro 或 Business 套餐，用量计入套餐额度；OpenAI 未在中国大陆提供服务。OpenRouter：提供免费模型，每天限 50 次请求；一项任务可能使用多次请求，部分服务商会保留收到的数据。 |
| **本地模型**（LM Studio、Ollama） | 免费。上下文长度须设为 32,000 或以上。 |

除对话和网页搜索外，其他功能均需使用支持工具调用的模型。

## 安装

1. 下载并打开[最新版本](https://github.com/wangkant/mibo/releases/latest)。
   - **Windows**<br>
     安装程序未经代码签名：如 SmartScreen 阻止运行，请选择“更多信息”，再选择“仍要运行”。
   - **macOS**<br>
     将 `mibo.app` 拖入“应用程序”。应用未经公证：首次打开时，请在“系统设置 › 隐私与安全性”中选择“仍要打开”。
2. 在首次启动的界面中连接模型。
3. 输入任务，例如 `把下载文件夹按类型整理好`。

安装文件由 GitHub Actions [根据本仓库的源代码构建](https://github.com/wangkant/mibo/actions/workflows/release.yml)。新版本会在应用内提示。数据保存在用户文件夹下的 `mibo` 文件夹中；卸载时默认保留，也可选择一并删除。

### 系统要求

| 平台 | 系统要求 | 浏览器与桌面程序、屏幕指引 |
|---|---|---|
| **Windows** | Windows 10 或 11（x64），无需管理员权限 | 支持 |
| **macOS** | Apple 芯片 | 不支持 |
| **Linux** | Python 3.10–3.14，[从源码运行](#从源码运行) | 不支持 |

定时任务在 Mibo 运行期间执行；错过的任务将在 Mibo 恢复运行后补充执行。

### 从源码运行

<details>
<summary>适用于 Linux 和 macOS</summary>

<br>

在 Debian 和 Ubuntu 上，请先安装所需的系统软件包：

```bash
sudo apt install git python3-venv libegl1 libnss3 \
  libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 libxkbcommon-x11-0
```

然后安装并启动 Mibo：

```bash
git clone https://github.com/wangkant/mibo
cd mibo
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e ".[app,web]"
mibo
```

</details>

## 文档

[更新日志](CHANGELOG.md)（英文） · [权限与审查规则](docs/readme/RULES.zh-CN.md) · [安全策略与数据说明](.github/SECURITY.md)（英文）

## 参与贡献

如需反馈问题或提出建议，请提交 [Issue](https://github.com/wangkant/mibo/issues)。开发环境与测试说明见[贡献指南](.github/CONTRIBUTING.md)（英文）。如发现安全漏洞，请按照[安全策略](.github/SECURITY.md)（英文）私下报告。

## 许可证

版权所有 Qiankang (Kant) Wang。Mibo 采用 [Apache License 2.0](LICENSE) 许可证。第三方组件适用[各自的许可证](NOTICE)，角色拓展包的立绘采用 [CC BY-NC-SA 4.0](data/characters/README.md) 许可协议。Mibo 按“现状”提供，不作任何形式的保证。本项目为独立项目，与本页提及的公司均无关联。

<a href="https://github.com/wangkant/mibo/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/wangkant/mibo/ci.yml?branch=main&style=flat-square&label=CI" alt="CI"></a> <a href="https://github.com/wangkant/mibo/releases/latest"><img src="https://img.shields.io/github/v/release/wangkant/mibo?style=flat-square&label=Release" alt="Release"></a>
