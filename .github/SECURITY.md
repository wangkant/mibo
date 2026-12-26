# Security policy

## Reporting a vulnerability

Report privately through GitHub: open the [Security tab](https://github.com/wangkant/mibo/security) and choose **Report a vulnerability**. Do not open a public issue.

Include the version (Settings › About, or `mibo --version`), how Mibo was installed, the operating system and the shortest steps that reproduce the problem. Do not include API keys, tokens or real conversations.

A first reply follows within about a week. A confirmed problem is fixed in a release and credited in the advisory and the changelog, unless you prefer not to be named. Please allow time for the fix to ship before publishing details.

Only the latest release receives fixes.

## In scope

A way around any of the following is a vulnerability:

- **Review and approval.** An action with an effect outside the app (on a site, in a program, in files, by command or through an MCP server) that runs without the auto-review or the approval that the [permissions and review rules](../docs/RULES.md) require for it, after auto-review denied it, or against a permission rule set in Settings.
- **Web pages.** Mibo pressing a button whose drawn text differs from the name the page gives it, writing into a field it recognizes as secret, or reading or operating a private window, a page of the browser itself, a tab of the user's that Mibo did not open or a site set to **Never allow**, also in a frame.
- **The command sandbox.** A command, or a script Mibo wrote to make a document, that reads or changes what is closed to it, or that reaches the network or changes another folder while it is confined to its own.
- **Secrets.** The character reading or typing a password, payment detail or verification code; an API key, a token or the phone's address reaching a log, a page, the model or another program; that address changed by anything but the user in Settings.
- **The local page.** It listens on 127.0.0.1 and requires the token in the link the app opens. A request from another site, device or user that reaches its API.
- **Granted scope.** Reading or changing files, programs or sites that those rules or the user's settings close to Mibo.
- **Fetches.** A link or image fetch that reaches a private network address.
- **Character packs.** Anything in a pack that runs or is fetched, or that reaches the model beyond the text shown before the pack was added.

## Out of scope

- A model saying something wrong.
- What a web page sends in the background or in hidden fields after a press that was reviewed or approved ([below](#web-pages-in-your-browser)).
- An attack that needs control of the computer or the home folder.
- Flaws in a model provider, a website, a skill, an MCP server or another dependency. Report those to their authors.

## Web pages in your browser

On Windows, Mibo opens a window of its own in your default browser, with your profile, or uses the page you have in front, and operates it from outside, as assistive software does. It was tested with Edge, Chrome and Firefox. On macOS and Linux, it only opens pages there. Mibo has no browser of its own since 0.6.0.

**What this means.** Mibo can act in every account you are signed in to in that browser. The rule **Never allow** closes a site to it, and Settings › Privacy & security can turn acting off.

**What Mibo cannot see.** From outside the browser, hidden fields, what the scripts of a page send and where a form sends it are not visible. Up to 0.5.0, the built-in browser held each request until it was checked; that is no longer possible. Auto-review evaluates a press by the fields in sight and their contents, the button, the text around it, the addresses of the page and its frame, and your words, and it is told each time what it cannot see. That holds for every press and every choice in a list but these: a link to another address, Enter in a search field of one line, and a box to tick or a list in a form whose own button is reviewed. A text of several lines for a field the page built itself is evaluated as well, since a line break is a key and may send it. Mibo follows a link by pressing it, so a page that makes the link do something else is noticed only afterwards; so is a box or a list of such a form that acts at once. Text a page sends while it is being typed cannot be held back either: what Mibo writes into a field may leave the page before any button is pressed. A card field that shows no label or other sign of its purpose may not be recognized as one.

**Names held against what is drawn.** A page tells a program the name of a button separately from what it shows, so a button that reads “Pay $279.00” can call itself “Next page”. Before Mibo presses a button, it compares a picture of the button with its name: first with the name drawn anew in the fonts of this computer, then with the text recognition of Windows, and, where neither can read it, with your model if that model reads images. If the texts differ, another element covers the button or nothing can read it, Mibo does not press it and tells you. Text recognition misreads single characters of small Chinese, Japanese and Korean words: where at least half of them agree and no sum is drawn, auto-review receives both texts and decides. The same goes for a field or a list, which shows what it holds. The comparison is also made for a control it would point out on your screen. A sum or a recipient that a page only tells programs of, and draws otherwise, is not named in a question; the picture in the question shows what stands there. A page whose drawn text is false as well is not caught by this.

**What stays yours.** Sign-ins, passwords, verification codes, card details and checks for humans. In a picture sent to the model, password fields, fields labeled as secret and the frames of payment, sign-in and human checks are covered. Private windows, the browser's own pages, extension pages and local files open in the browser are neither read nor operated, nor is a tab that you open or go to in the window Mibo works in. When you go to another tab there, **Continue** brings the one Mibo worked in back.

**A page can notice.** Chromium tells nothing of a page that another window covers whole. To read one, Mibo puts a narrow strip of its window at the edge of the screen for a moment, and the page can tell that it became visible and moved. After auto-review or your approval, Mibo therefore reads the page once more before it presses: the button and what is drawn on it, the words beside it, the fields, the recipient and the sum. In a list whose rows change under their buttons, it presses nothing until it has looked again. What a page changes in the instant of the press itself is not caught.

**While you type.** Mibo works behind the window you use. Where a page accepts input only in front, Mibo waits until you pause, acts in one step and gives the front back. Keys you press in that moment are held and passed to your window in order; they are not kept.

## Showing and drawing on the screen

The marks Mibo draws over a window on Windows change nothing in it and need no approval. The program behind them is not told of them, and they do not appear in screenshots. To place them, Mibo reads the window under the same rules as for operating it. Beside a button that costs money stands a sentence of the app instead of the model's, and nothing is drawn over a password field.

## Scripts that make documents

A script Mibo writes to make a document or a chart runs on the app's own Python. Windows 11 with the updates of November 2026 or later, macOS and recent Linux let it change only the folder of that chat and give it no network access, so nothing is asked. Elsewhere it is read and reviewed first, like any command, and a check inside Python catches mistakes but is no barrier against a hostile script. Pages it has drawn to pictures reach no network. An Office file made this way is freed of what it would fetch by itself as it is opened: whatever stands outside the file, such as a picture, a template or another workbook, fields and formulas that fetch, and pages of the web put in whole. Links to press stay, and so does what came with a file of yours.

## What holds a command

Auto-review evaluates a command before it runs. The system then limits what the command can do where that evaluation was wrong. Mibo checks once each time it runs that this computer enforces the limits of the second and third rows.

| System | Limits |
|---|---|
| Windows 10 and 11 | Every command runs without administrator rights, under a restricted token and in a job it cannot leave, and cannot read Mibo's own folder apart from its skills. It also cannot read the data of browsers, password managers, wallets and chat apps, nor write to a place where something starts by itself; SSH and cloud keys are open only to a command that needs the network, and a command evaluated as read-only cannot change anything. A program that a command opens, such as an editor, has the access of the account apart from administrator rights and Mibo's own folder. At the Standard level, the network and the Task Scheduler are not closed to a command. The Enhanced level, which requires one administrator approval, closes the network to commands that do not need it, although names can still be looked up, and the Task Scheduler to every command that does not open a program. At the Off level, only the restricted rights and the limits on Mibo's own folder remain |
| Windows 11 with the updates of November 2026 or later | In addition, unless the level is Off, a loop, a script or a command-line program runs without network access and can change only its own folder. A command that cannot work this way, such as one that needs the network, the Recycle Bin or Git Bash, has the limits of the row above |
| macOS (`sandbox-exec`) and Linux (Landlock and seccomp) | A command that only reads is rebuilt from programs and options that Mibo knows to read only, and can change nothing, reach no network and read no key files. One that changes files runs without network access and can change only its own folder. Where the system enforces no such limits, the first is held by that check alone, and the second runs with the account's permissions once auto-review approves it, as does one that needs the network or other folders |

**Undo** is separate from these limits: it restores files that Mibo changed from copies made beforehand. It does not take back what a command or a page sent, and the reply states what could not be restored.

## Data and network

| Destination | What is sent | When |
|---|---|---|
| The model provider the user chose | Chat messages, relevant memory, the text or images of pages, windows and files used for a reply, and the actions that auto-review evaluates | Each model call |
| OpenAI (`auth.openai.com`, `api.openai.com`), after **Sign in with ChatGPT** | At sign-in: the app's name, a random identifier of this installation and, for an account used before, its email address. OpenAI returns the account's identifier, name, email address and profile picture; Mibo keeps the identifier and the email address. Then the renewal of the sign-in, the account's list of models, and what any model provider is sent | At sign-in; about once an hour while the plan is in use; each model call. Work in the background uses the plan only when the user allows it |
| Fallback, vision and embedding endpoints | Parts of the same | Only when set in Settings or `settings.json` |
| Websites and public feeds | Ordinary page requests: signed out when Mibo reads a public page or feed itself, with the user's session in the user's own browser | When a page is read or operated. A scheduled task opens the addresses in its instructions. Once a chat has read a page or a file, an address that neither the user nor what was read gave enters those instructions only if auto-review approves it, and with Strict protection not at all |
| Brave or Tavily with the user's API key; without one, the keyless engines ddgs asks (Yahoo, Startpage, Mojeek, DuckDuckGo) | A short search query | When a reply needs a search |
| Openverse and Wikimedia Commons | A short search query, and the request for a picture chosen | When a document needs an openly licensed photograph |
| GitHub (`api.github.com`; `github.com` and its file host) | A request for the latest release and, for a new version, its checksums and signature; when **Update** is selected, the installer. Each request carries only Mibo's version number, and GitHub sees the IP address | The check at most once a day, or hourly after a failed one, and when **Check for updates** is selected; `UPDATE_CHECK_ENABLED=false` turns the automatic check off |
| charune.com, the project's site at Cloudflare | The same requests, only where GitHub does not answer or refuses, or a download from it is slower than 250 kB/s, interruptions included. The site sees the IP address, Mibo's version and which file is requested; it keeps no log of its own, and Cloudflare handles the request as for any site. It fetches the files from GitHub without passing on who asked. Nothing it returns is used without the release's Ed25519 signature: it cannot offer an unsigned or older version, but it could withhold a newer one, or damage a download so that it is refused | As above |
| GitHub, npm, PyPI, the MCP Registry | Catalog and version lookups | When the skills or connectors are opened in Settings, at most once a day |
| The skill's or character pack's host; nodejs.org or GitHub for Node.js and uv, or their public mirrors | Downloads | When the user adds a skill or a character, or installs a connector that needs them |
| MCP servers the user added | What the character passes to their tools | When a tool is used |
| The messaging service the user set for the phone: ntfy (ntfy.sh or an own server), the user's own Telegram bot, or a group robot of WeCom or Feishu | A scheduled task's title and its message, and the text of a question that has waited a minute without a key or the mouse being used (on Linux, that has waited a minute); with **Title only**, a task's title or that a question waits, and nothing more, as always for a question of a temporary chat. Links are replaced by the site's name, passwords, one-time codes and card numbers that Mibo recognizes are masked as in the chat, and nothing can be answered from there | Off until the user sets an address in Settings › General, which sends one test message; then when a task that goes to the phone has a message, or such a question waits. The service, and anyone else who can read that topic or group, can read everything else that is sent |

| Kept | Where |
|---|---|
| Settings | `settings.json` in the home folder and, for when that file is damaged, `settings.json.last` with what it last held; both are readable only by its user and never hold an API key |
| API keys and tokens for models, search, MCP servers and connectors, and the phone's address | The system credential store (Windows Credential Manager, macOS Keychain, Secret Service); on a system with none, `credentials.json` in the home folder, readable only by its user, and Settings › General says so |
| The sign-in with ChatGPT: access and refresh tokens, the account's identifier and email address, and Mibo's registration for that account | The same credential store. The tokens go to OpenAI alone, and a backup never contains them. Signing out ends the session at OpenAI and deletes the tokens; where OpenAI does not confirm the end, Settings › Model says where to disconnect Mibo in ChatGPT. The identifier, the email address and the registration stay for the next sign-in until a reset |
| Data from the built-in browser of 0.5.0 and earlier: sign-ins, saved passwords, history | The old browser profile in the home folder (`runtime/desktop/browser`). Mibo no longer uses it and does not read its passwords. It is kept until the user selects **Delete** beside **Data from the built-in browser**, in the chat after the update or in Settings › General, which removes it for good |
| Memory, chats and history | `runtime/` in the home folder |
| Characters the user added | `runtime/desktop/characters/` in the home folder |
| Copies of files for **Undo** | `runtime/checkpoints/` in the home folder, for up to 30 days; those of a temporary chat are deleted when Mibo closes. A backup never contains them |
| Permission rules, and approvals of sites, folders, programs and connectors | `runtime/desktop/` in the home folder. A backup never contains them, and a restore does not change them |

Pages read in the user's browser may be used for a reply: their titles and text then go to the model provider, never the contents of a password field. Mibo no longer keeps a history of the pages read. For the character's own comments, the program in the foreground is recognized on this device; the model is sent only the kind of activity, in one short request for each comment.

## What the character may open and run

The [permissions and review rules](../docs/RULES.md) say when an action needs approval. In detail:

| Area | Rule |
|---|---|
| Files | The user folder and other drives may be read, and files there created, copied, renamed and moved; each turn's changes can be undone. A folder set to view only in Settings is read but never changed, and a folder whose access was revoked needs approval before it is used. A whole drive, a system folder or a folder that holds passwords or keys cannot be granted |
| Never read | Locations that hold passwords, keys, browser profiles or other programs' data, and the app's own folder; a field that the system marks as a password field, which is never typed into either |
| Approval every time | A change to a location from which something starts by itself: Startup, a program's or Windows' folder, a folder on `PATH`, Git hooks, attributes and submodules, pip's settings, a virtual environment's activation scripts, `.vscode` and a shell's startup file. A project's tool files (`package.json`, a Makefile, `pyproject.toml`) go to auto-review and are never changed by auto-edit |
| Screenshots | Only the window that is operated, never another window or the whole screen, and only where it cannot be operated otherwise. With **Screenshot-based control** off, approval is asked in the chat before one is sent |
| Other programs | The model determines the kind of each program once, from its file; a program whose kind cannot be determined is not operated without approval |

`mibo guards` lists each location the sandbox closes, and any it could not close.
