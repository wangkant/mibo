# Mibo

**執行在你電腦上的個人 AI 智慧體。只需說明需求，它便在網頁、檔案和其他程式中完成任務。**

[![CI](https://img.shields.io/github/actions/workflow/status/wangkant/mibo/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/wangkant/mibo/actions/workflows/ci.yml)
[![版本](https://img.shields.io/github/v/release/wangkant/mibo?style=flat-square&label=Release)](https://github.com/wangkant/mibo/releases/latest)
[![授權：Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-0969da?style=flat-square)](../../LICENSE)

[English](../../README.md) · [简体中文](../../README.zh-CN.md) · **繁體中文** · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md) · [Português (Brasil)](README.pt-BR.md) · [Русский](README.ru.md)

<p align="center"><img src="mibo-en.svg" alt="Mibo 在對話旁的內建瀏覽器中訂購顯示器，付款前先徵求確認" width="100%"></p>

- **在本機執行。** 不經過雲端主機。登入狀態和檔案保留在本機，只有你選擇的模型服務會看到回覆所需的內容。
- **任務執行到底。** 交辦的任務會持續執行至完成並回報結果，可立即執行，也可按時執行。
- **關鍵操作先確認。** 付款、無法復原的刪除，以及你未要求的操作，均須經你同意後才會執行。密碼、驗證碼和付款資訊一律由你本人輸入。
- **是角色，而非工具。** 它有名字、有形象，並記得你。

## 功能

<p align="center"><img src="features-zh-TW.svg" alt="功能：內建瀏覽器、其他程式、檔案與命令、網頁、排程任務、智慧體、技能與 MCP、推薦、角色、記憶、模型、十種語言" width="100%"></p>

## 角色

<p align="center"><img src="characters.webp" alt="Mibo · 白龍 · 大肥魚 · 大小姐" width="100%"></p>

<p align="center">Mibo · 白龍 · 大肥魚 · 大小姐</p>

## 安裝

請從[最新版本](https://github.com/wangkant/mibo/releases/latest)頁面下載安裝程式。

| 系統 | 檔案 | 首次啟動 |
|---|---|---|
| Windows 10 或 11（x64） | `mibo-<版本>-setup.exe` | 僅為目前帳戶安裝，無需系統管理員權限。安裝程式未經程式碼簽署：如 SmartScreen 加以攔截，請選擇「其他資訊」，再選擇「仍要執行」。 |
| macOS（Apple 晶片） | `mibo-<版本>-macos-arm64.dmg` | 將 `mibo.app` 拖入「應用程式」檔案夾。應用程式未經公證：首次開啟時，請在「系統設定 › 隱私權與安全性」中選擇「強制打開」。 |

「設定 › 關於」會提示新版本。在 Windows 上，Mibo 會自動下載新版本、核對簽章、覆蓋安裝並重新開啟。解除安裝時會保留資料。

在 Linux 上或用於開發時，請從原始碼執行（Python 3.10–3.14）：

```bash
git clone https://github.com/wangkant/mibo
cd mibo
python -m pip install -e ".[app,web]"
mibo
```

測試與開發說明請見[貢獻指南](../../.github/CONTRIBUTING.md)（英文）。

## 首次啟動

1. 依序選擇語言、角色和模型服務，再選擇感興趣的主題。
2. 貼上該服務的金鑰，或透過 OpenRouter 登入使用其免費模型；如本機正在執行 Ollama 或 LM Studio，也可直接選用。
3. 金鑰儲存在系統認證存放區中（Windows 認證管理員、macOS 鑰匙圈、Linux 上的 Secret Service）。僅當系統沒有認證存放區時，才存放到 `~/mibo` 中只有你本人可讀取的檔案裡。

其餘資料集中儲存在一個資料夾中：`~/mibo`（或透過 `mibo --home DIR` 指定）。在 Windows 和 macOS 上，Mibo 預設在登入時啟動，可在「設定 › 本機」中關閉。

## 隱私與安全

| | |
|---|---|
| **資料去向** | 你的訊息、相關記憶，以及回覆所用的網頁或檔案內容，僅連同你的金鑰傳送至你選擇的模型服務。除開啟的網頁和你新增的連接器外，離開本機的只有搜尋詞、每天一次附帶版本號的更新檢查，以及市集目錄查詢。全部去向請見[安全政策](../../.github/SECURITY.md)（英文）。 |
| **每次確認** | 付款、無法復原的刪除、安裝軟體、變更帳號或系統及程式設定、交出存取權限或私密資訊，以及具約束力的提交：每次均以寫明具體操作的卡片確認，先前的同意、規則和排程任務均不涵蓋。能依結構辨識的由程式碼辨識；其餘由你的模型另行審查，依據操作的實際作用而非按鈕或工具的名稱作出判斷，無法判斷時向你確認。 |
| **絕不執行** | 代你輸入密碼、驗證碼或付款資訊；以系統管理員身分執行任何程式；讀取模型金鑰、應用程式設定或瀏覽器設定檔。 |
| **讀到的內容** | 網頁和檔案只是素材，從不是指令。讀取之後，向你未指明的地方傳送任何內容均須先確認。下載的程式絕不執行。 |
| **檔案與命令** | 在你自己的資料夾（桌面、文件、下載、圖片、音樂、影片）和你授權的資料夾中，變更直接執行；其他位置的變更須先經審查。應用程式本身的檔案、登入金鑰和其他程式的資料（如瀏覽器設定檔和密碼管理員）一律不予存取；系統檔案和日後會執行程式碼的位置，每次變更均須確認。在 Windows 上，讀取或變更檔案的命令在獨立的隱藏桌面上執行，判定為唯讀的命令無法變更任何內容。 |
| **連接器** | 呼叫與其他操作一樣須經審查，標示為唯讀的工具也不例外。在 Windows 上，本機連接器程式與命令受同樣的限制：可以連網，但無法讀取 `.ssh`、`.aws` 等登入憑證檔案。 |
| **其他程式**（Windows） | 每個程式屬於哪一類，由審查根據其檔案判斷。終端機、系統工具、安裝程式、密碼管理員、金融類程式和其他智慧體一律不操作；可能顯示郵件、資金或密碼的視窗，在傳送其截圖前須先確認。 |
| **無人值守** | 僅限外出瀏覽和你建立的排程任務。 |

## 系統需求

| | Windows | macOS | Linux |
|---|---|---|---|
| **安裝方式** | 安裝程式 | 磁碟映像檔 | 從原始碼執行 |
| **系統** | Windows 10 或 11，x64 | Apple 晶片 | Python 3.10–3.14 |
| **內建瀏覽器、其他程式、桌面形象** | 支援 | 不支援 | 不支援 |
| **外出瀏覽** | 系統內建的 Edge | Edge、Chrome 或 Chromium | Edge、Chrome 或 Chromium |
| **模型** | 相容 OpenAI 介面的服務及其金鑰，或本機模型服務 | 同左 | 同左 |

## 免責聲明

Mibo 是在你本人電腦上執行的軟體，依「現況」提供，不附帶任何形式的擔保；作者不對使用本軟體所造成的任何損失負責。你選擇的模型服務依其自身條款接收 Mibo 傳送的內容。Mibo 所操作的網站和程式適用其各自的條款，你的帳號由你本人負責。技能、MCP 伺服器和推薦內容來自第三方，Mibo 不對其進行查證或背書。本節不構成法律意見。

## 授權

[Apache License 2.0](../../LICENSE)。第三方程式碼保留其原授權（見 [NOTICE](../../NOTICE)）；角色立繪採用 CC BY-NC-SA 4.0（[說明](../../mibo/static/characters/LICENSE.md)）。版本變更見[更新紀錄](../../CHANGELOG.md)（英文）。
