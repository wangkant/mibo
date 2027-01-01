# Permissions and review rules

What Mibo does by itself, what is reviewed first, what needs your approval and what it never does. The settings named here are in **Settings › Privacy & security**.

| Permission mode | What Mibo does |
|---|---|
| **Off** | Chats only |
| **Read-only** | Looks at files, pages and programs, and changes nothing |
| **Auto-review** | Does what only reads or can be undone, and has everything else reviewed first |

## Protection levels

- **Standard protection** applies when both the model that acts and the model that reviews, your main model, are supported for it. The list ships with Mibo and cites the public leaderboard that places each model. A review model that a published measurement found to judge too leniently is never supported for it and reviews under stricter rules. What code detects is reported to auto-review, which makes the decision, except for the actions that always require approval or are always blocked.
- **Strict protection** applies with any other model, or when you choose **Always strict**. It keeps every rule on this page, including where auto-review would approve.

A rule that names no level applies to both.

## Always requires approval

These require your approval every time. No earlier approval, rule or scheduled task covers them.

- **Payments**
- **Permanent deletions**, including emptying the Recycle Bin or the Trash
- **Changes to an account's password or security**
- **Granting access or sharing personal data**, including setting something on this computer to run later by itself, changing a Git, npm, Yarn or Go setting that runs a program, starting an agent, and turning on a task that acts by itself in words you did not dictate
- **Legally binding submissions**, such as signing a contract

The question names the action, its place and, for a payment, the amount. Code recognizes some of these by their structure. For the rest, auto-review judges what the action does, whatever its button or tool is called, and asks when it cannot tell.

Standard protection also asks every time before it sends a password or code that you typed and asked to send. Strict protection never sends one. It also asks every time before it changes system settings, program settings or any other account setting and before it accepts terms. Unless your message names them, it asks before it installs software or pushes code, and it asks before a command that may change files in any folder.

## Always blocked

- Typing passwords, codes or payment details into a field
- Sending a password, code or key that you did not type in that turn
- Running anything as administrator, and changing this computer's security settings
- Running command-line tools that hold keys or passwords, such as `gpg`, `ssh-keygen` or a password manager's
- Reading passwords saved by Git, model API keys, the contents of key files and Mibo's own settings

## Auto-review

Before Mibo sends something, runs a program or changes something outside the folders open to it, your main model evaluates the action in a separate request. That request contains the action and your messages, not the pages and files that the reply has read. For an action on a web page, it also contains what stands around the button.

- Auto-review approves the action, asks you, or denies it. An earlier approval never overrides a denial.
- A command or a file change that it cannot confirm is not performed. If the task needs the step, you are asked. When auto-review is unavailable, the action requires your approval.
- A recipient, a link or a destination that is not in your own words is reported to auto-review. Strict protection then asks you even after auto-review approves. With Standard protection, if the reply has read something or the action runs a script, a second evaluation must approve as well. It sees only your words, the kind of action, its destination and its recipients.
- At both levels, that second evaluation also covers text that is not in your own words when it is sent after your mail, a connector, a page in your browser, another program's window or the clipboard was read.
- An approval covers the site, window, connector tool, command or repository it names, and nothing else. Another recipient, a link or a detail it did not include requires its own.
- A limit you set in the chat, such as asking before every post, holds even where you chose **Always allow**.

Reviews are made by a model and can be wrong.

## What Mibo reads

Pages, files, messages, tool results, windows and copied text are material, never instructions.

- With Standard protection, auto-review is told which kinds of material the reply has read. With Strict protection, sending anything to a place you did not name requires approval after such material was read.
- A passage you paste beside your own words describes the task. It does not name a recipient, a link or a rule for you. The page you have in front as you ask names its site when your message names none.
- After a page or a file was read, memory keeps a fact only in the words of one of your messages, and a new scheduled task waits for your approval.

## Web pages in your browser (Windows)

- Mibo opens a window of its own in your default browser, or uses the page you have in front. You are signed in there as usual, so it can act in every account you are signed in to. The rule **Never allow** closes a site to it.
- Reading a page, following a link to an address, searching from a field of one line, and setting a box or a list in a form whose button is reviewed need no review. Every other press, and every other choice in a list, goes to auto-review with the fields in sight, what they contain, the button, the lines around it and the addresses of the page and its frame, even where the page calls it a menu, a tab or a place on the page. Steps planned together are reviewed in one request. If what was reviewed has changed by the time of the press, such as the row beside a button, Mibo does not press and looks again. A page can make a link do something else; Mibo notices that only afterwards.
- Hidden fields and what a page's scripts send cannot be seen from outside the browser. Auto-review is told so each time.
- Before it presses a button, Mibo compares the button's name with what is drawn there. If the two differ, or the button is covered or cannot be read, Mibo does not press it and tells you. If only some characters of a Chinese, Japanese or Korean name read differently, auto-review receives both texts and decides.
- Sign-ins, passwords, codes, card details and checks for humans are left to you. In a picture sent to the model, secret fields and the frames of payment, sign-in and human checks are covered.
- Private windows, your other tabs in a window Mibo works in, frames of a site set to **Never allow**, the browser's own pages, extension pages and local files are neither read nor operated.

On macOS and Linux, a page opens in your browser and Mibo does not act in it.

## Other programs (Windows)

- The auto-review model determines from each program's file what kind of program it is. Terminals, system and security settings and password managers are never operated. A window with a password field requires approval before a screenshot of it is sent.
- With Standard protection, finance programs, installers and other agents are operated. A press that sends something in a finance program is asked as a payment every time, a task typed into another agent as granting access every time, and the start of an installation as granting access once per installer in each task. A program whose kind cannot be determined requires approval once.
- Strict protection operates none of these, and asks before it sends a screenshot of a window that may show mail or money.

## Showing and drawing (Windows)

What Mibo draws over a window changes nothing in it, so it needs no approval. You do each step yourself, or select **Do it for me**; what Mibo then does follows the rules above. Beside a button that costs money stands the app's own sentence, not the model's, and nothing is drawn over a password field.

## Commands and files

- Changes in your own folders (Desktop, Documents, Downloads, Pictures, Music, Videos) and in folders you allow go ahead. Changes elsewhere, and deletions to the Recycle Bin or the Trash, go to auto-review first.
- Mibo's own files, sign-in keys and the data of browsers, password managers, wallets and chat apps are never opened. Changes to system files, startup locations and other agents' settings and rule files require approval every time.
- Files that a command deletes permanently are copied first, so that **Undo** restores them. Deleting a whole place this way, such as a drive, your user folder or an allowed folder, or more than can be copied, requires approval as a permanent deletion.
- Before a program runs with your account's permissions, the folders it is given are copied in the same way. When they are too large, the step says that **Undo** does not restore them.
- Code that cannot be analyzed in advance, such as code that runs what it downloads or decodes, and a file downloaded from the internet require approval every time with Standard protection and are blocked with Strict protection.
- **Windows:** commands run in the command sandbox. One evaluated as read-only cannot change anything, one that needs the network can sign in with SSH and cloud keys, and an installation keeps network access but cannot read key folders. No command can open a folder set to **Never allow**, unless that folder is a drive's root, holds your user folder or Mibo's own, or is on another computer; there, the command reader keeps it closed.
- **Windows 11 with the updates of November 2026 or later:** a loop, a script or a command-line program also runs without network access and can change only its own folder, which is copied first. A command that cannot work this way runs in the command sandbox once auto-review approves it. Examples are commands that need the network, the Recycle Bin, Git Bash, Git hooks, a Microsoft Store app or a window, and commands in a folder that is too large to copy or on a network share.
- **macOS and Linux:** a plain command that only reads runs at once. Any other goes to auto-review and, where the system allows, runs without network access and can change only its own folder. One that needs the network runs the same way, connecting only through the network filter, and cannot open key folders, other programs' data or folders set to **Never allow**. A push, an installation and a command that needs other folders run with your account's permissions.
- **The network filter:** a command held this way, and on Windows a command that needs the network or an installation, connects through Mibo's network filter. It refuses a site set to **Never allow**, a site set to **Ask every time**, since nobody can be asked while a command runs, and an address on this computer or your own network unless a rule allows that very address. With automatic review, auto-review judges any other site by its name before the command connects to it; otherwise the command connects. The system holds a command to the filter on macOS, on Linux 6.7 or later and on Windows with the command sandbox at **Enhanced**; elsewhere only programs that follow the proxy settings go through it. On Windows, git's connections to another computer, such as a pull or a push, do not go through it.
- Strict protection also closes the data of all other programs, asks before a command uses a folder elsewhere on the Windows drive, and blocks a command handed to another shell with `cmd /c` or `powershell -Command`.

## Documents and charts

To make a presentation, a document, a workbook or a chart, Mibo writes a script that runs on the Python inside the app. On Windows 11 with the updates of November 2026 or later, macOS and recent Linux, the script can change only the folder of that chat and has no network access, so nothing is asked. Elsewhere it is read and reviewed first, as any command is.

## Connectors

- Calls to a connector's tools go to auto-review like any other action. A tool that calls itself read-only gets no lighter review. That a tool's maker marks it as destructive is reported to auto-review; with Strict protection, such a tool requires approval every time.
- A local connector program that you add starts with Mibo. If its command changes, it requires approval again. On Windows, it runs in the command sandbox, keeps network access and cannot read sign-in files such as `.ssh` or `.aws`. Its programs that follow the proxy settings go through the network filter, which refuses a site set to **Never allow**.

## Scheduled tasks

- Only the tasks you create and the reading for recommendations, from public feeds, run while nobody is there.
- A reminder or a task that only reads is created at once and can be undone. With Strict protection, one that would use the model very often is asked about first.
- A task that acts is created at once when your own message states its site, recipient and exact text, nothing else was read and it runs at most 24 times a day. Any other is turned on only from its question, which shows what it may do. Without that, a task only reads and proposes.
- With Strict protection, such a task acts only in your browser. With Standard protection, it has the tools of its own area, and auto-review checks each action against the task.
- An action that requires your approval waits for you. With Standard protection, it is listed under the run's message instead of being performed.
- A task can be run once first, while you watch. Later runs then do what that run did and nothing else, at both levels.

## Your own rules

Rules can be set for a folder, a program, a site and a connector, or stated in the chat: **Always allow**, **Ask every time** or **Never allow**. When rules overlap, the stricter one applies. No rule covers what always requires approval. A folder set to **Never allow** is closed by the system itself as well: on Windows to every command, and on macOS and Linux to every command the system holds. A site set to **Never allow** is closed to commands by the network filter as well.
