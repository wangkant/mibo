<p align="center"><sub><a href="../../README.md">English</a> · <a href="../../README.zh-CN.md">简体中文</a> · <b>繁體中文</b> · <a href="README.ja.md">日本語</a> · <a href="README.ko.md">한국어</a> · <a href="README.es.md">Español</a> · <a href="README.fr.md">Français</a> · <a href="README.de.md">Deutsch</a> · <a href="README.pt-BR.md">Português</a> · <a href="README.ru.md">Русский</a></sub></p>

<p align="center"><img src="../../mibo/static/app.png" alt="" width="80" height="80"></p>

<h1 align="center">Mibo</h1>

<p align="center"><b>在個人電腦上執行的開放原始碼 AI 代理程式</b></p>

<p align="center">製作文件，整理檔案，檢索網頁，按時執行工作。<br>在 Windows 上，還可在你的瀏覽器和其他程式中操作，並在螢幕上指出操作位置。</p>

<p align="center"><a href="https://github.com/wangkant/mibo/releases/latest"><picture><source media="(prefers-color-scheme: dark)" srcset="windows-dark.svg"><img src="windows.svg" alt="下載 Windows 版" height="46"></picture></a>&nbsp;&nbsp;<a href="https://github.com/wangkant/mibo/releases/latest"><picture><source media="(prefers-color-scheme: dark)" srcset="mac-dark.svg"><img src="mac.svg" alt="下載 macOS 版" height="46"></picture></a></p>

<p align="center"><sub>Windows 10 / 11 · macOS（Apple 晶片） · <a href="#從原始碼執行">Linux（從原始碼執行）</a> · 免費 · Apache 2.0 授權</sub></p>

<p align="center"><picture><source media="(max-width: 640px)" srcset="hero-en-phone.webp"><img src="hero-en.webp" alt="Mibo 主視窗（英文介面）。左側為對話：使用者要求依據「文件」中的第四季銷售資料製作簡報，回覆附有完成的檔案；右側為簡報的投影片，包括封面、業績數字和每月圖表。" width="100%"></picture><br><sub>Windows 版英文介面，圖中內容為範例</sub></p>

## 主要功能

**製作文件**<br>
製作簡報、Word 文件、活頁簿和圖表，版面依內容設計，均可在 Office 中編輯。可在現有簡報和範本的基礎上續寫。無需安裝 Office 或 Python。

**整理檔案**<br>
尋找、整理和編輯電腦中的檔案。每次回覆均列出所做的變更，並支援復原。

**瀏覽器與桌面程式（Windows）**<br>
在你自己的瀏覽器中填寫表單、比較網頁、完成其他工作，直接使用現有的登入狀態；也可操作已安裝的程式。螢幕頂端的操作列顯示目前步驟，可隨時停止。已在 Edge、Chrome 和 Firefox 中測試。

**螢幕指引（Windows）**<br>
在目前視窗上以線條、箭頭和簡短說明指出點選和填寫的位置。每一步由你操作，也可隨時交給 Mibo 完成。

<p align="center"><img src="works-en.webp" alt="Mibo 在瀏覽器中填寫圖書館的會議室預約表單。螢幕頂端的操作列顯示目前步驟，並提供停止按鈕。" width="410"> <img src="shows-en.webp" alt="Mibo 指出續借圖書的位置：圈出「Renew all」按鈕，並附上簡短說明。螢幕頂端的操作列可將其餘步驟交給 Mibo。" width="410"></p>

**網頁檢索**<br>
搜尋網頁，閱讀網頁和文件，回答附有來源連結。無需註冊搜尋服務。

**排程任務**<br>
依設定的時間執行工作，監測網頁、價格和資料夾的變化，並將結果傳送到對話或手機。

<p align="center"><img src="files-en.webp" alt="依類型整理下載資料夾：逐項列出 11 個檔案的移動，並提供復原選項" width="410"> <img src="schedule-en.webp" alt="每日要聞彙整：已建立的排程任務，以及隔天早上附有來源連結的首次結果" width="410"></p>

**快速開啟**<br>
在任何程式中按 Ctrl+Alt+Space（Windows）或 ⌃⇧Space（Mac）即可開啟。

**記憶**<br>
保存對話中的重要資訊和計畫，供後續工作使用。可隨時修改或刪除。

**技能與連接器**<br>
透過 `SKILL.md` 技能擴充功能，透過 MCP 連接器接入郵件、行事曆、筆記等服務。

**代理程式與角色**<br>
支援建立多個代理程式，分別設定指示並保留獨立的對話。可加入其他角色的擴充套件，也可用[角色設計工具包](../../docs/character-kit/README.md)（英文）自行製作。

## 隱私權與安全

- **本機儲存**：對話、記憶和登入資訊保存在你的電腦上，無需註冊 Mibo 帳戶。
- **資料傳輸**：產生回覆所需的內容會傳送至你選擇的模型服務商；使用本機模型時，這些內容不會離開你的電腦。[資料與網路說明](../../.github/SECURITY.md)（英文）
- **操作審查**：僅讀取資料或可以復原的操作直接執行，其他操作須先通過獨立審查。審查過程接收你的要求和具體操作，不接收所讀網頁和檔案的全文。
- **操作確認**：付款、永久刪除、變更帳戶安全設定、授予存取權、提供個人資訊，以及提交具有法律約束力的內容，每次均需你確認。
- **敏感資訊**：Mibo 不會填寫密碼、驗證碼和付款資訊，相關步驟由你完成。
- **復原變更**：檔案變更最長可在 30 天內復原，無法還原的檔案會逐一列出。

操作審查由你選擇的模型完成，結果可能有誤。在你的瀏覽器中，Mibo 可使用所有已登入的帳戶，但無法看到網頁在背景傳送的內容。請核對重要工作的執行結果。[權限與審查規則](RULES.zh-TW.md)

## 模型與費用

Mibo 免費提供。模型由你選擇，使用費用以各服務商的規定為準。

| 連接方式 | 費用與要求 |
|---|---|
| **API 金鑰** | 由服務商計費，可在 Mibo 中設定每月上限。應用程式按名稱列出 16 家服務商，也可填寫其他相容 OpenAI 的位址。其中 Gemini、Groq、OpenRouter 和智譜 GLM 提供免費額度。 |
| **帳戶登入**（OpenAI、OpenRouter） | OpenAI：需訂閱 ChatGPT Go、Plus、Pro 或 Business 方案，用量計入方案額度。OpenRouter：提供免費模型，每天限 50 次請求；一項工作可能使用多次請求，部分服務商會保留收到的資料。 |
| **本機模型**（LM Studio、Ollama） | 免費。上下文長度須設為 32,000 或以上。 |

除對話和網頁搜尋外，其他功能均需使用支援工具呼叫的模型。

## 安裝

1. 下載並開啟[最新版本](https://github.com/wangkant/mibo/releases/latest)。
   - **Windows**<br>
     安裝程式未經程式碼簽署：如果 SmartScreen 阻止執行，請選擇「其他資訊」，再選擇「仍要執行」。
   - **macOS**<br>
     將 `mibo.app` 拖入「應用程式」檔案夾。App 未經公證：第一次開啟時，請在「系統設定 › 隱私權與安全性」中選擇「強制打開」。
2. 在首次啟動的畫面中連接模型。
3. 輸入工作，例如 `把下載資料夾裡的檔案依類型整理好`。

安裝檔由 GitHub Actions [依本儲存庫的原始碼建置](https://github.com/wangkant/mibo/actions/workflows/release.yml)。新版本會在 App 內提示。資料保存在使用者資料夾下的 `mibo` 資料夾中；解除安裝時預設保留，也可選擇一併刪除。

### 系統需求

| 平台 | 系統需求 | 瀏覽器與桌面程式、螢幕指引 |
|---|---|---|
| **Windows** | Windows 10 或 11（x64），無需系統管理員權限 | 支援 |
| **macOS** | Apple 晶片 | 不支援 |
| **Linux** | Python 3.10–3.14，[從原始碼執行](#從原始碼執行) | 不支援 |

排程任務在 Mibo 執行期間進行；錯過的任務會在 Mibo 恢復執行後補做一次。

### 從原始碼執行

<details>
<summary>適用於 Linux 和 macOS</summary>

<br>

在 Debian 和 Ubuntu 上，請先安裝所需的系統套件：

```bash
sudo apt install git python3-venv libegl1 libnss3 \
  libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 libxkbcommon-x11-0
```

然後安裝並啟動 Mibo：

```bash
git clone https://github.com/wangkant/mibo
cd mibo
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e ".[app,web]"
mibo
```

</details>

## 文件

[更新記錄](../../CHANGELOG.md)（英文） · [權限與審查規則](RULES.zh-TW.md) · [安全政策與資料說明](../../.github/SECURITY.md)（英文）

## 參與貢獻

如需回報問題或提出建議，請提交 [Issue](https://github.com/wangkant/mibo/issues)。開發環境與測試說明見[貢獻指南](../../.github/CONTRIBUTING.md)（英文）。如發現安全漏洞，請依照[安全政策](../../.github/SECURITY.md)（英文）私下回報。

## 授權

版權所有 Qiankang (Kant) Wang。Mibo 採用 [Apache License 2.0](../../LICENSE) 授權。第三方元件適用[各自的授權](../../NOTICE)，角色套件的圖像採用 [CC BY-NC-SA 4.0](../../data/characters/README.md) 授權。Mibo 依「現狀」提供，不作任何形式的保證。本專案為獨立專案，與本頁提及的公司均無關聯。

<a href="https://github.com/wangkant/mibo/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/wangkant/mibo/ci.yml?branch=main&style=flat-square&label=CI" alt="CI"></a> <a href="https://github.com/wangkant/mibo/releases/latest"><img src="https://img.shields.io/github/v/release/wangkant/mibo?style=flat-square&label=Release" alt="Release"></a>
