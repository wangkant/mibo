<p align="center"><sub><a href="../../README.md">English</a> · <a href="../../README.zh-CN.md">简体中文</a> · <a href="README.zh-TW.md">繁體中文</a> · <b>日本語</b> · <a href="README.ko.md">한국어</a> · <a href="README.es.md">Español</a> · <a href="README.fr.md">Français</a> · <a href="README.de.md">Deutsch</a> · <a href="README.pt-BR.md">Português</a> · <a href="README.ru.md">Русский</a></sub></p>

<p align="center"><img src="../../mibo/static/app.png" alt="" width="80" height="80"></p>

<h1 align="center">Mibo</h1>

<p align="center"><b>パソコンで動作するオープンソースのパーソナル AI エージェント</b></p>

<p align="center">文書の作成、ファイルの整理、ウェブの調査、タスクの定時実行に対応します。<br>Windows では、お使いのブラウザーやほかのプログラムも操作し、画面上で操作する場所を示します。</p>

<p align="center"><a href="https://github.com/wangkant/mibo/releases/latest"><picture><source media="(prefers-color-scheme: dark)" srcset="windows-dark.svg"><img src="windows.svg" alt="Windows 版をダウンロード" height="46"></picture></a>&nbsp;&nbsp;<a href="https://github.com/wangkant/mibo/releases/latest"><picture><source media="(prefers-color-scheme: dark)" srcset="mac-dark.svg"><img src="mac.svg" alt="macOS 版をダウンロード" height="46"></picture></a></p>

<p align="center"><sub>Windows 10 / 11 · macOS（Apple シリコン） · <a href="#ソースから実行">Linux（ソースから実行）</a> · 無料 · Apache License 2.0</sub></p>

<p align="center"><picture><source media="(max-width: 640px)" srcset="hero-en-phone.webp"><img src="hero-en.webp" alt="Mibo のウィンドウ（英語表示）。左はチャットで、「ドキュメント」にある第 4 四半期の売上からプレゼンテーションを作る依頼と、完成したファイルが付いた返信。右はそのスライドで、表紙、業績の数値、月別のグラフ。" width="100%"></picture><br><sub>Windows 版の英語表示。内容はサンプルです</sub></p>

## 主な機能

**文書の作成**<br>
プレゼンテーション、Word 文書、ブック、グラフを内容に合わせたデザインで作成します。いずれも Office で編集できます。既存のスライドやテンプレートに追加することもできます。Office や Python のインストールは不要です。

**ファイル**<br>
パソコン内のファイルを検索、整理、編集します。返信には変更の一覧が表示され、元に戻せます。

**ブラウザーとデスクトップ プログラム（Windows）**<br>
お使いのブラウザーで、サインイン済みの状態のままフォームの入力やページの比較などを行います。インストール済みのプログラムも操作できます。画面上部のバーに現在の手順が表示され、いつでも停止できます。Edge、Chrome、Firefox で動作を確認しています。

**画面上のガイド（Windows）**<br>
使用中のウィンドウの上に線、矢印、短い説明を描き、クリックする場所や入力する内容を示します。各手順はご自身で進め、残りを Mibo に任せることもできます。

<p align="center"><img src="works-en.webp" alt="Mibo がブラウザーで図書館の会議室予約フォームに入力しているところ。画面上部のバーに現在の手順と停止ボタンが表示されている。" width="410"> <img src="shows-en.webp" alt="Mibo が本の貸出延長の方法を示しているところ。「Renew all」ボタンが丸で囲まれ、短い説明が添えられている。画面上部のバーから残りの操作を任せられる。" width="410"></p>

**ウェブの調査**<br>
ウェブを検索し、ページや文書を読み、出典へのリンクを付けて回答します。検索サービスへの登録は不要です。

**スケジュール タスク**<br>
指定した時刻にタスクを実行し、ウェブページ、価格、フォルダーの変化を確認して、結果をチャットまたはスマートフォンに届けます。

<p align="center"><img src="files-en.webp" alt="ダウンロード フォルダーを種類別に整理した結果。移動した 11 個のファイルが一覧で示され、元に戻すボタンがある" width="410"> <img src="schedule-en.webp" alt="毎日のニュース要約。作成されたスケジュール タスクと、出典へのリンクが付いた翌朝の最初の結果" width="410"></p>

**すばやく開く**<br>
Windows では Ctrl+Alt+Space、Mac では ⌃⇧Space で、どのプログラムの上にも開きます。

**メモリ**<br>
会話に出た事実や予定を保存し、以後のタスクに使用します。内容はいつでも変更または削除できます。

**スキルとコネクタ**<br>
`SKILL.md` 形式のスキルで機能を追加し、MCP コネクタでメール、カレンダー、メモなどのサービスに接続します。

**エージェントとキャラクター**<br>
それぞれ独自の指示とチャットを持つ複数のエージェントを作成できます。ほかのキャラクターはパックとして追加でき、[キャラクター デザイン キット](../../docs/character-kit/README.md)（英語）で自作することもできます。

## プライバシーと安全性

- **ローカル保存**：チャット、メモリ、サインイン情報はお使いのパソコンに保存されます。Mibo のアカウントは不要です。
- **データの送信**：返信に必要な内容は、選択したモデル プロバイダーに送信されます。ローカル モデルを使う場合、内容はパソコンの外に出ません。[データとネットワーク](../../.github/SECURITY.md)（英語）
- **操作の審査**：読み取りだけの操作と元に戻せる操作はそのまま実行されます。それ以外は、事前に別の審査を受けます。審査に渡されるのは依頼と操作の内容で、読み取ったページやファイルの全文は渡されません。
- **確認**：支払い、完全な削除、アカウントのセキュリティの変更、アクセス権の付与、個人情報の提供、法的拘束力のある提出は、毎回確認が必要です。
- **認証情報**：パスワード、確認コード、支払い情報を Mibo が入力することはありません。これらの手順はご自身で行います。
- **元に戻す**：ファイルの変更は最長 30 日間元に戻せます。復元できないファイルは一覧で示されます。

審査は選択したモデルが行うため、誤ることがあります。お使いのブラウザーでは、サインイン済みのすべてのアカウントが操作の対象になり、ページが裏で送信する内容は Mibo から見えません。重要なタスクは結果を確認してください。[権限と審査のルール](RULES.ja.md)

## モデルと料金

Mibo は無料です。モデルの利用には、選択したプロバイダーの規約と料金が適用されます。

| 接続方法 | 料金と条件 |
|---|---|
| **API キー** | プロバイダーから請求されます。Mibo で月間上限を設定できます。アプリには 16 のプロバイダーが名前順に並び、OpenAI 互換のほかのアドレスも指定できます。Gemini、Groq、OpenRouter、Zhipu GLM には無料枠があります。 |
| **アカウントでのサインイン**（OpenAI、OpenRouter） | OpenAI：ChatGPT Go、Plus、Pro、Business のいずれかのプランが必要で、利用分はプランの上限に含まれます。OpenRouter：無料モデルを 1 日 50 リクエストまで利用できます。1 つのタスクで複数のリクエストを使うことがあり、受け取ったデータを保持するプロバイダーもあります。 |
| **ローカル モデル**（LM Studio、Ollama） | 無料。コンテキスト長を 32,000 以上に設定する必要があります。 |

チャットとウェブ検索以外の機能には、ツール呼び出しに対応したモデルが必要です。

## インストール

1. [最新リリース](https://github.com/wangkant/mibo/releases/latest)をダウンロードして開きます。
   - **Windows**<br>
     インストーラーにはコード署名がありません。SmartScreen で実行が止められた場合は、「詳細情報」を選び、続いて「実行」を選んでください。
   - **macOS**<br>
     `mibo.app` を「アプリケーション」フォルダーにドラッグします。アプリは公証を受けていません。初めて開くときは、「システム設定」の「プライバシーとセキュリティ」で「このまま開く」を選んでください。
2. 最初の画面でモデルを接続します。
3. タスクを入力します。例：`ダウンロード フォルダーを種類別に整理して`

リリースは GitHub Actions で[このリポジトリからビルド](https://github.com/wangkant/mibo/actions/workflows/release.yml)されています。新しいバージョンはアプリ内で案内されます。データはユーザー フォルダーの `mibo` フォルダーに保存され、アンインストール時に削除を選ばない限り残ります。

### 動作環境

| プラットフォーム | 条件 | ブラウザーとデスクトップ プログラム、画面上のガイド |
|---|---|---|
| **Windows** | Windows 10 または 11（x64）。管理者権限は不要 | 対応 |
| **macOS** | Apple シリコン | 非対応 |
| **Linux** | Python 3.10～3.14、[ソースから実行](#ソースから実行) | 非対応 |

スケジュール タスクは Mibo の起動中に実行されます。実行できなかったタスクは、Mibo が再び起動したときに 1 回実行されます。

### ソースから実行

<details>
<summary>Linux と macOS での手順</summary>

<br>

Debian と Ubuntu では、先に必要なシステム パッケージをインストールします。

```bash
sudo apt install git python3-venv libegl1 libnss3 \
  libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 libxkbcommon-x11-0
```

続いて Mibo をインストールして起動します。

```bash
git clone https://github.com/wangkant/mibo
cd mibo
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e ".[app,web]"
mibo
```

</details>

## ドキュメント

[変更履歴](../../CHANGELOG.md)（英語） · [権限と審査のルール](RULES.ja.md) · [セキュリティ ポリシーとデータの流れ](../../.github/SECURITY.md)（英語）

## 貢献

問題の報告や機能の提案は [Issues](https://github.com/wangkant/mibo/issues) へお願いします。開発環境とテストについては[貢献ガイド](../../.github/CONTRIBUTING.md)（英語）をご覧ください。脆弱性は[セキュリティ ポリシー](../../.github/SECURITY.md)（英語）に従い、非公開で報告してください。

## ライセンス

Copyright Qiankang (Kant) Wang. Mibo は [Apache License 2.0](../../LICENSE) で提供されます。サードパーティのコンポーネントには[それぞれのライセンス](../../NOTICE)が、キャラクター パックの画像には [CC BY-NC-SA 4.0](../../data/characters/README.md) が適用されます。Mibo は「現状のまま」、いかなる保証もなく提供されます。独立したプロジェクトであり、このページに記載された企業とは関係ありません。

<a href="https://github.com/wangkant/mibo/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/wangkant/mibo/ci.yml?branch=main&style=flat-square&label=CI" alt="CI"></a> <a href="https://github.com/wangkant/mibo/releases/latest"><img src="https://img.shields.io/github/v/release/wangkant/mibo?style=flat-square&label=Release" alt="Release"></a>
