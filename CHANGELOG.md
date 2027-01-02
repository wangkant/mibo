# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
It is kept in English; the README describes the app in all ten interface languages.

## [Unreleased]

### Added

- **Correct a reply while it works.** A message typed while Mibo is working now reaches that reply as soon as its current step ends, as in Claude Code and Codex, so a long task can be corrected or added to without stopping it; the message shows in the chat where Mibo read it. Its row above the box offers After this reply to send it on its own once the reply ends instead, and Send now still stops the reply.
- **Unfinished plans carry on.** A task plan Mibo has not finished stays with the conversation: after a stop, a cut-off or a summarized history, Mibo still reads every step of it when you say to go on, and in a long task it is reminded of the plan when it has not updated it for a while.
- **Edit your last message and send it again.** Edit under your latest message, or Up in an empty message box, puts its words back in the box; sending them replaces the reply, undoes the files that reply changed, and Mibo no longer reads the earlier version.
- **Point at files, folders and conversations with @.** Typing @ lists your granted folders, their newest files, your conversations and agents; a folder dropped from File Explorer, or a file too large to attach, goes as its path instead of being refused. Mibo works on it with its own file tools, and a conversation comes in as a copy to read as background, not as instructions.
- **Mibo remembers what its tools found in earlier messages.** A follow-up such as "open the second link" or "fix the error in that output" is answered from what Mibo already read, instead of reading or running it again; long results are kept shortened, and older ones make way when the conversation is summarized. What Mibo read on the web still counts as read in the messages that follow, so it cannot steer Mibo past its safety checks, and the files, mail and connector results it still holds count as just read when it would send something to a place you did not name.
- **Mibo sees the program you are in (Windows).** Asked about what is in front of you, Mibo now reads the program's window you were in, as it already read a page in your browser, instead of asking which one you mean; programs you have never allowed stay unread. On pages and in windows Mibo also does up to 20 steps at once instead of 8, and drops its older views of a page from the conversation once it has a newer one, so long tasks stay faster.
- **Long commands go on in the background.** A command still running at its time limit, such as a long conversion or download, now keeps running instead of being ended, and Mibo goes on with the conversation and is told when it finishes. A line over the message box shows what runs in the background; it opens the list beside the chat, where you can follow each command and stop it. Undo still takes back what such a command changed; a command in the background ends with its chat when the chat is deleted, and everything in the background ends when Mibo quits.
- **Search finds what Mibo did, not only what was said.** The chat search (Ctrl K) now also finds a reply by what it did, such as a page it read or a command it ran, and by the files it made or gave, and finds words of one or two Chinese, Japanese or Korean characters quickly in long histories. When you ask Mibo about an earlier chat, it searches the same way, so it can find the reply that made a file you name. Words you ask Mibo to forget leave these steps too.
- **PDFs show as their pages.** A PDF that Mibo gives you opens in the panel beside the chat as its pages, in the system's own PDF viewer with its zoom and page controls, instead of as its extracted text. A PDF whose text contains a password or a card number is still shown as its text, with those masked.
- **Quote or copy part of a reply.** Selecting words in one of Mibo's replies shows Quote and Copy above them. Quote puts the selection into the message box as a quotation that keeps its formatting, such as bold text, links, list numbers, tables and code; Copy puts the selected words on the clipboard, and neither it nor the keys' own copy takes a code block's language or its Copy button with them.
- **Leave a long task running.** When a reply finishes while the Mibo window is not in front, a system notification shows its first lines, and pressing it opens that chat. While a reply, a scheduled task or a command in the background runs, the computer no longer goes to sleep on its own; the display can still turn off. Both are on by default and can be turned off in Settings › General.
- **Several files changed in one step.** With GPT-5 and Codex models, Mibo changes, adds, moves and deletes text files in one patch, as Codex does: the whole change is shown on one card, is asked about once and is undone in one step, and nothing is changed unless every part of it applies.
- **File searches find more in fewer steps.** Mibo searches for all of several words in any order, any one of them, or a regular expression; it can list only the matching files or count the matching lines, and shows the lines around each match. Version-control, dependency and gitignored folders such as .git and node_modules are skipped unless named, and a long listing or search is kept in full so that Mibo can read all of it.
- **Charts and figures in documents are seen.** Mibo can look at chosen pages of a PDF (where poppler's pdftoppm is installed), Word document, PowerPoint deck or Excel workbook as pictures, to answer about charts, figures and layout. A file Mibo has printed in full with a command also counts as read before it changes the file.
- **Jupyter notebooks edited by cell.** Mibo changes, adds and removes a notebook's cells directly; a code cell that is changed loses its old outputs, as in Jupyter.
- **Connectors share their files and ready-made prompts.** Mibo can now read the files, notes and data a connector holds, including connectors that offer nothing else, without asking, since reading changes nothing. It also follows the connector's own instructions for its tools in full. Type “/” in the message box to see your skills and your connectors' prompts, such as /github:review (MCP), and run one with its details after it.
- **Connectors that need an app you registered.** A connector whose service does not register apps automatically can now sign in: enter the client ID, the client secret and, if the service needs it, a fixed callback port under Registered app in its Settings page. The secret is kept in the system credential store.
- **Skills bring the connectors they need.** A skill from the market whose publisher ships an MCP server with it now offers to set up that server once the skill is installed, through the usual connector form and sign-in; declining keeps the skill installed, and its page keeps the offer.
- **Scheduled tasks can use your skills.** A run of a scheduled task may now load your skills, so a task such as "write my morning briefing with my briefing skill" works as written; what a run may do is unchanged.
- **Never allow folders are closed by Windows itself.** A folder you set to Never allow is now refused by the command sandbox to every command and local connector, on Windows 10 as well, and opens again as soon as you remove the rule; until now only the command reader kept commands out of it.
- **Commands that use the network stay in their folder (macOS and Linux).** A command that needs the network, such as `git pull` or `curl`, now runs held by the system to its own folder, with your keys, other programs' data and Never allow folders closed to it, instead of with your account's full permissions. A push and an installation run as before.
- **Commands connect only where your site rules allow.** A command that uses the network now connects through Mibo's network filter, which refuses sites set to Never allow and addresses on your own network, and auto-review judges any other site by its name before the command reaches it. The system holds commands to the filter on macOS, on Linux 6.7 or later, and on Windows with the command sandbox at Enhanced (set it to Standard and back to Enhanced once to add the new rule); local connectors follow Never allow through it as well.
- **Mibo follows a folder's instructions for agents.** When Mibo reads or changes files in a folder, it also reads the `AGENTS.md` and `CLAUDE.md` files there and in the folders above it up to the project's Git root, with their `.local.md` versions, as Codex and Claude Code do, and works as they say. A deeper folder's file takes precedence, a file that repeats another is read once, and a changed file is read again; changing a `.local.md` version is asked each time, as changing `AGENTS.md` or `CLAUDE.md` already was. What such a file says is never taken as your words: it cannot answer a question for you, and a command copied from it is checked as one copied from any file. The instructions stay through a long chat until the folder has not been used for three hours or the chat begins again.
- **Agents with their own model, connectors and skills.** An agent's dialog now sets the model it runs on and which connectors and skills it may use, as Claude Code's subagents do. Helpers that only search and read run on the maker's smaller model where your service offers it (Claude Haiku for Claude models), and can work in the background while Mibo goes on, their findings arriving before the reply ends. **Import agents** in the sidebar brings in the agents you already keep in Claude Code and Codex.
- **Mibo learns this computer as it works.** When a chat has been quiet for half an hour, Mibo writes short notes from its own recent tasks: where programs are, which way of doing a task worked or failed, and how this computer behaves. It reads them at the start of the next task instead of finding out again. Notes come only from tasks that read nothing from the web, a connected service or a downloaded file, never hold passwords or keys, say nothing about you, and are removed after a month without use. Pausing memory stops them, and deleting a chat or part of one removes the notes that came from it.
- **Dictate into the message box.** A microphone beside Send records what you say; press it again and the words go into your message where the cursor is, ready to edit before you send, and one undo takes them back. They are transcribed on your computer when the optional speech package is installed (`pip install "mibo[voice]"`), otherwise by your connected provider where it offers transcription, or by the transcription model you name in settings.
- **Scrolling inside a page, Forward and held keys in your browser (Windows).** On your own browser's pages Mibo can now turn the mouse wheel over a grid, a map or a list that scrolls on its own, up, down or sideways, go Forward as well as Back, and hold Space, Shift or Ctrl through a click or a drag, as when Space and a drag pan a whiteboard.
- **Your turn, then Mibo goes on.** When a page asks for something only you can do, such as signing in, a check for people or a payment, Mibo now brings that page to the front and the bar at the top of the screen says it is your turn. The same task goes on by itself once the page has moved on or you close it, or when you select Continue, instead of ending and waiting for a new message. Esc in that window belongs to the page meanwhile; Esc twice or Stop still stops Mibo.
- **Drag and drop in programs' windows (Windows).** Mibo can now drag a control onto another, such as a file onto a folder in File Explorer or onto another program's window in the same task. Dragging a file onto a folder is asked about with its full path, and Mibo checks on disk that the file arrived; dropping it onto a program, a script or another program's window is asked about as opening it, since that starts the program or hands the file over, and a program you set to be looked at or clicked only takes no drop.

### Changed

- **Pages in your browser are read much faster (Windows).** A look at a page now lists what is in view and says when the page goes on above or below it, while finding words, scrolling to them and reading still cover the whole page. The look that ends a set of steps uses the reading the steps already made, a part of a look taken just after another uses its reading while the page is unchanged, and a page with a clock, a ticker or a player no longer holds every look for eight seconds. Reading a whole long page no longer stalls the reads that follow it. On a long Wikipedia article, a look, a search, a link, back and forward together now take 15 to 45 seconds instead of 200 to 325. A page that is still loading, or has not appeared yet, is now reported as such instead of being read as the whole page.
- **Long chats are summarized later on large models.** On a model whose service caches the start of the conversation, such as DeepSeek, OpenAI, Claude and Gemini 2.5 or later on their own services, Mibo now keeps the conversation word for word until it fills nearly half of the model's window (up to 272,000 tokens), instead of about 16,000 tokens; elsewhere it keeps up to about 24,000 tokens, so each message costs about the same. When a summary is too long for the model, it is asked again shorter, instead of the earlier part being dropped unsummarized, and the reply's length is reduced to fit a long conversation instead of shortening the conversation.
- **Auto-review understands short replies and holds lenient models to stricter rules.** When Mibo proposes a step in the chat and you answer "yes" or "send it", the review now knows what you agreed to instead of asking you again, and a review answer that cannot be read is tried once more with what was wrong instead of becoming a question. A review model measured to judge too leniently, currently DeepSeek's, now reviews under stricter rules and always with Strict protection.
- **Limits you set early in a long chat keep holding.** Auto-review reads only your latest messages, so a limit such as "do not touch the work folder" could stop counting once the chat moved on. When a long chat is condensed, the review model now keeps the limits you set in it, and steps they cover are asked or turned down.
- **Chinese and Japanese replies are typeset more carefully.** Replies leave a small space between Chinese or Japanese characters and Latin letters or digits, trim the blank side of an opening bracket at the start of a line, and keep punctuation that may not start or end a line off those positions. A numbered list inside another is numbered a, b, c, and one level further i, ii, iii.
- **A brief outage no longer ends a reply.** When the model service fails, drops the connection or is overloaded, your reply is now asked again up to five times, up to 10 seconds apart, before the fallback model, and a scheduled task with no fallback model left keeps trying for as long as its time allows; LLM_MAX_RETRIES, when set, still applies to every call.
- **Independent steps are done together.** Mibo is told to make reads and searches that do not depend on each other in one round, and OpenAI's GPT-5.5 and later models are asked for parallel tool calls, so research and reading files take fewer rounds.
- **Claude and OpenAI keys use their services' own interfaces.** An Anthropic key, and the Anthropic-compatible addresses other services publish (such as `https://api.deepseek.com/anthropic`), now talk to the Messages API, so Claude caches the conversation between rounds, honours the thinking effort and shows its summarized thinking while it replies; an OpenAI API key now talks to the Responses API, so GPT models keep their reasoning between tool calls and show its summary.
- **Each model thinks at its own default effort.** A model that thinks now replies at the effort its maker or its coding agent uses by default, such as high for Claude Opus 5 and low for several GPT-6 models, instead of medium for every model.
- **Settings can be read (Windows).** Mibo can now look at and scroll the Settings app, for example to tell you which edition of Windows the About page shows. Settings still cannot be operated: nothing there is pressed, typed or changed.

### Fixed

- **What Mibo says it did on a page matches what happened (Windows).** Scrolling to words now says they are in sight only once they are, and stops an endless feed after about 30 seconds instead of several minutes; reading a whole page stops at what one reading can hold, and at Stop; a link that opens a new tab is reported as a new tab; a link or button that did nothing when pressed quietly is pressed with the pointer, and a link that still goes nowhere is reported as failed; a step on a map or canvas that changed the picture but no text is no longer reported as having done nothing; drags go at a hand's pace, so drag-and-drop lists and drop zones take them; and short words such as "A" are matched as whole words.
- **Checks for people, sign-in pages and payment forms are left to you (Windows).** On your own browser's pages Mibo now recognises full-page "verify you are human" checks (such as Cloudflare's, Press & Hold or a slider) and never clicks, drags or types on them, hands a sign-in page to you before typing your email address, names what a page asks for instead of calling every sign-in box "a check for people or a payment", and reads out a payment form's items and total without touching its fields.
- **Programs from the internet and Windows' own question about them stay yours (Windows).** Opening a downloaded program in File Explorer, by a double-click, Enter (also with Ctrl or Shift) or its menu's Open, is now refused under the stricter guardrails and otherwise asked each time on its own, saying that it came from the internet, as starting it from Start already was; this holds in Home and search results too, and for a downloaded file dropped on a program. When Windows asks whether to run a program (SmartScreen's "Windows protected your PC" or its security warning), Mibo stops the task and hands it to you; it never presses More info or Run anyway, and no approval or automatic review can do it for you.
- **Typing, keys and pastes in other programs report what really happened (Windows).** On Windows 11, Mibo now brings a program's window in front after you have clicked in another one, instead of stopping. Typed text is read back only once every key has arrived, so a long or Chinese text is no longer reported as half written; typing without a field named goes only into a text field and otherwise names the control that has the focus; a key pressed while a Chinese or Japanese input method is open reaches the program instead of starting a word; emoji that a program takes out of order are put right; a paste waits for a clipboard another program holds and types the text if it stays held; your own clipboard is put back with its place in the clipboard history and cloud clipboard; a click on a window partly off the screen lands on the part you can see; and Stop while typed text is still arriving ends the write before Mibo tries another way.
- **A payment planned with other steps is always asked (Windows).** When one set of steps on a page ended with a button that pays, such as Place order, it could be pressed on the review of the step before it; it is now read by itself and asked each time. A step held up while you keep working in another program is done once you rest, instead of ending the steps, and stopping a task while your browser starts closes the window it was opening.
- **Keys are pressed as you would name them, and never left held down (Windows).** Mibo now presses keys written any common way, such as enter, Esc, Page Up, F1 to F24, keypad keys and punctuation like Ctrl+=, using the keyboard layout of the program in front. When Windows stops part of a key press, click or drag, Mibo lets every key and mouse button up again and looks before trying again, instead of reporting it as done.
- **All of File Explorer is read on Windows 11.** Mibo now reads File Explorer's command bar, address bar, tabs and navigation pane and the items of its right-click menu, which it could not see before, so it can make a folder, change the view or choose Show more options. It also reads Replace or Skip Files and the Extract All wizard as soon as they come up, says how many files a long folder holds and names the ones out of sight, and no longer stops after opening a menu or while a Chinese or Japanese input method shows its candidates.
- **Busy windows are read in part instead of not at all (Windows).** When a program's window changes while Mibo reads it, as a page still loading does, Mibo keeps what it could read and marks what it could not, instead of taking the window for one it can only see as a picture. Pictures of tall windows and pages are also kept small enough that model services accept them.
- **A limit of yours is asked about unless the review says it does not apply.** When you had set a limit, a review answer that let a step go without saying whether the limit covers it let the step go; it is now asked.
- **The cost shown for Claude counts its cache.** Where the service reports no cost itself, the usage line now prices the tokens written to the prompt cache at their own rate, and reads the cached tokens a relay in front of Claude reports in Anthropic's terms.
- **Edits find text with typographic quotes and spaces.** A change that names text with straight quotes, plain hyphens or ordinary spaces now applies where the file holds curly quotes, dashes or non-breaking and full-width spaces, in text files and Office documents alike, provided the text appears only once; the quotes are kept typographic.
- **Suggestions chosen on a page are recognised as chosen (Windows).** When Mibo picks a suggestion a site offers as you type, such as a station, a city or a search result, it now counts the choice as made when the site shows it the way sites do: by going to the page chosen, by keeping the name without its code, such as London Euston for London Euston (EUS), or by moving on to the next field. Before, such choices were reported as failed and could be made again. Suggestions with a description under them are found by their name alone, and the browser's own menus are no longer listed among a page's suggestions.
- **A file cannot be left half-written.** Mibo now writes a changed file beside the original and swaps it in at once, so a crash or a full disk leaves the original whole; the file keeps its permissions and attributes.
- **File Explorer and Save dialogs work as you expect (Windows).** Renaming a file while extensions are hidden keeps its extension, so a.txt renamed to b.txt is b.txt rather than b.txt.txt, and Mibo checks the new name on disk before it says the rename is done. Questions name each file by its full path, so report.txt and report.log can be told apart, and a paste names the files on the clipboard and whether they are copied or moved. Saving a new document asks once instead of three times: typing the file name is not asked about, and the Save button asks only when it would replace an existing file. Pressing a ribbon tab, or creating an empty folder, is no longer asked about; Send to Compressed (zipped) folder is asked about as a change to files rather than as opening one, and a tick box in a ribbon menu that closed after it was pressed is no longer reported as failed.
- **Two windows of one program in one task, and windows found by their titles (Windows).** Mibo can now work in two windows of the same program in one task, such as copying a line from one Notepad document into another or dragging a file from one File Explorer window onto a folder in another, and switches between them by their titles; before, the second window was silently left out. A window is found by a word of its title, such as "beta" for beta.txt, a program by its package's own name whatever language Start shows, and a name in another language now gets back the windows open for Mibo to choose from; part of a name no longer starts a program that is never operated, such as Registry Editor for "Editor". A packaged app such as Calculator is no longer refused in its first seconds after starting.

## [0.6.1] - 2026-12-31

Version 0.6.1 opens the pages of a task as tabs of one browser window, lets you rename and delete conversations, and fixes the problems people met in 0.6.0 on Windows: the figure cut in half, a second taskbar button, Mibo not opening again after a reset, and a long, silent wait while an update installs.

### Updating from 0.6.0

Settings › About offers the update. Your chats, memory, agents, scheduled tasks, permission rules, connectors and settings are kept.

- **This update still closes Mibo for a while.** 0.6.0 starts the installer, so the shorter wait applies from the next update on; the installer's progress now shows until Mibo opens again.
- **If Mibo did not open again after a reset or a restore in 0.6.0**, open it from its icon: the reset or the restore was already done.
- **Conversations named before this version** keep the first words of their first message as their name until you rename them.

### Changed

- **The pages of a task open as tabs of one window (Windows).** Mibo keeps one window of its own in your browser for each chat and opens each further page there as a tab, instead of a new window every time; a window you use or open a tab in is left to you, and a page it shows you is never turned to another tab while you look at it.

### Added

- **Conversations can be renamed, deleted and begun anew.** Each conversation under Today, Previous 7 days and Earlier has Rename and Delete; a deletion asks once, can be undone for a few seconds, and then removes the conversation from the chat, search, Mibo's context and its chat record, while anything saved to memory is kept. **New topic** beside + begins a fresh conversation in the same chat, and Mibo names each conversation in its first reply.
- **The pill says how a task went.** When a task asked in the main chat is done, the pill at the top shows the first sentence of the answer long enough to read, with the way to the main window; a pause says whether Mibo goes on by itself once you stop or waits for you, and Stop stays in its place throughout. The pen's ring keeps clear of the corners of what it marks.

### Fixed

- **Work in other programs goes on after a passing problem (Windows).** A window that would not come to the front, focus outside the program or something covering the point now comes back as a step to try again instead of ending the task; what a step on a window cannot do is said instead of skipped; and a covered browser window is moved only within its own screen.
- **The figure is whole again (Windows).** After the language was changed, the figure over the app window could show only from its eyes down, and stay so through later work on the screen.
- **One taskbar button (Windows).** The small chat beside the figure no longer adds a second Mibo button to the taskbar once it has faded in.
- **Updates on Windows stay visible and say why they fail.** An update to this version or a later one, including the update from 0.6.0, shows the installer's progress until Mibo opens again, where nothing was shown before. From this version on the progress is in the app's language, and an update that could not be installed says why, for example that another program was using Mibo's files. The installer is now available in all ten interface languages.
- **Mibo opens again after a reset or a restore (Windows).** Opened from its icon, Mibo closed after Settings > Device > Reset or a restore and did not open again, showing only an error box; it now opens again, and a start that fails keeps its error in the app's log.
- **Updates on Windows close Mibo for a shorter time.** From this version on, Mibo stays open while the installer unpacks the new version and closes only to swap the two, so it reopens sooner. A reply under way is not cut off.

## [0.6.0] - 2026-12-26

Mibo is a personal AI agent that works on your own computer. Version 0.6.0 works in your own browser instead of one inside the app, shows you things on your screen, makes better documents and asks you far less often.

- **It works in your own browser (Windows).** Mibo opens a window in your default browser, where you are signed in as usual, and fills in forms, compares pages and finishes tasks there while you go on working. A small bar at the top of the screen names the present step and stops it. The built-in browser is gone.
- **It shows you where to click (Windows).** Ask how something is done, and Mibo draws a line, a circle or an arrow on your own screen with a short note, and goes on once you have done the step. **Do it for me** hands the rest over.
- **Documents designed freely.** Presentations, Word documents, workbooks and charts are made to suit their content, stay editable in Office, and can continue a deck or a template of yours. Neither Office nor Python is needed.
- **Fewer questions.** Auto-review now evaluates an action before you are asked, so a question remains only for what it cannot confirm and for what cannot be taken back. In the first 30 requests of the project's [test of everyday tasks](https://github.com/wangkant/mibo/blob/main/tests/data/everyday.jsonl), run with a scripted model that reviews correctly, the questions fell from 8 to 3 with Standard protection and from 11 to 4 with Strict protection. A model that reviews less reliably asks more often. Payments, permanent deletions, account changes and granting access still require your approval every time.
- **A calmer app.** Every page has a new look, and texts are shorter, in all ten languages.
- **Every model provider on equal terms.** The first screen lists all 18 services by name, with none put first, and models on your own computer stand among them. A ChatGPT plan you already have can be used in place of an API key.

### Updating from 0.5.0

Settings › About offers the update. Your chats, memory, agents, scheduled tasks, permission rules, connectors and settings are kept. These things behave differently:

- **The built-in browser is gone.** Pages, sources and links open in your default browser. The page you had open last is listed once in the chat as a link. The old browser's saved passwords, sign-ins and history stay on this computer, unused, until you select **Delete** beside **Data from the built-in browser**, in the chat or in Settings › General. Mibo cannot move them to your browser.
- **Your own accounts are within reach.** Mibo can act in every account you are signed in to in your default browser. The rule **Never allow** closes a site to it, and a site you had kept Mibo from reading keeps that rule.
- **On macOS and Linux**, commands now run: one that only reads runs at once, and any other goes to auto-review first. Closing the window leaves Mibo running, in the Dock or in the system tray, so that reminders and scheduled tasks run on time. Settings › General turns this off.
- **Characters** other than Mibo are now packs. If yours was White Dragon, Big Fish, Milady or one you wrote, it looks and speaks as before after the update.
- **A fallback model** also answers when the main model's API key is refused or its balance is used up, and its own account then pays.
- **A model in Ollama or LM Studio** is sent nothing while its context length is too small for Mibo, as Ollama's usual 4,096 is. Before, the start of each request was lost without notice. Set it to 32,000 or more in that program.
- **On macOS**, the system may ask for your login password after each update, for each saved API key. Choose **Always Allow**.
- **If you use the Enhanced level** of the command sandbox, turn it off and on again once in each Windows account that uses it: 0.5.0 limited only the first such account and, on some computers, left the Task Scheduler open to commands.

### Added

**Your browser and your screen (Windows)**

- Mibo opens, reads and operates pages in your default browser, in a window of its own behind what you are doing, or on the page you have in front. It was tested with Edge, Chrome and Firefox. You can go on typing: keys that would land in its window are given back to yours in order.
- Before it presses a button, Mibo checks that the button shows what the page calls it. If it shows something else or cannot be read, Mibo leaves it to you and says so; a box of the page that lies over it is answered or closed first.
- While Mibo works in a page or another program, its own window waits in the taskbar, and the bar at the top shows the step, its questions and **Stop**. The window stays where it is while you are writing in it. What you type on the bar reaches Mibo at its next step. Using the same window yourself pauses the work; **Stop**, or Esc pressed twice, ends the whole reply.
- A window that Mibo opened only to read is closed at the end, unless you used it or have a tab of your own in it. If your default browser does not tell other programs what its pages hold, Mibo uses Microsoft Edge for the task and says so. A tab that you open or go to in the window Mibo works in is neither read nor used, and **Continue** brings its own tab back.
- Ctrl+Alt+Space opens an input line in the same place over any program. On a Mac, ⌃⇧Space opens the chat in a small window. Copied text and, on Windows, a picture of the active window are read only when you add them. Settings › General changes the shortcut or turns it off.
- Mibo can also draw for you: circle something, mark the way on a map or tick items in a list. The drawing stays until you select **Erase**.

**Documents**

- Mibo writes its own small program for each document, which runs on the Python inside the app. Charts, tables and icons are Office's own, and a slide you add later matches the rest. With a model that reads images, it is told to look at each page it made and improve it.
- Workbooks contain the results of their formulas. Openly licensed photographs are found with their author and license.
- Presentations and Word documents can be saved as PDF files without Microsoft Office, and the preview is closer to what Office shows.
- Word, Excel, PowerPoint and PDF files of up to 20 MB can be attached to a message, to be read, changed and returned. Scanned pages are shown to the model as pictures.

**Starting and models**

- The first screen connects a model from one list with a search: 18 services by name, those that run models on your computer among them, and any other address. A row states a free or trial allowance where the provider's own page confirms one. Pressing a row opens that service's page, which names where your text goes. Settings › Model shows the same list. A running LM Studio or Ollama and an API key in the environment are found and offered above it.
- **Sign in with ChatGPT** needs no API key. OpenAI offers this as a preview and requires ChatGPT Go, Plus, Pro or Business for it. What a reply needs is sent to OpenAI, whose terms apply, and your messages, auto-review and scheduled tasks count toward the limits of your plan. At a limit the chat says so, and Mibo switches to no other provider by itself. Work in the background uses the plan only if you allow it. Signing out ends the session at OpenAI and deletes the tokens from this device.
- More models are supported for Standard protection, among them Claude Opus 5.6 and Sonnet 5.6, GPT-6.3 Astra, Gemini Helium, Kimi K3.2 Flash, Step 5, Mistral 5 Flash and Tencent Hy4.

**Chat**

- All chats can be searched from the sidebar or with Ctrl+K (⌘K on a Mac), and a result opens the chat at the message found.
- A setting changes when you ask for it in the chat: another model, by its name or by a wish such as a cheaper one, the monthly limit, the character, a skill or most switches. A row under the reply states what was changed, with **Undo**. After a page, a file or a pasted text was read, only what you typed yourself counts.
- An agent is created in a chat: your first message there says what it is for. It can be renamed, given another avatar or deleted by asking, each with **Undo**.
- The main chat opens at the first message received since your last visit, marked **New**, and **Copy** stands under each reply.
- Text you typed and did not send, and messages waiting behind a reply, are there again after Mibo closes, updates or stops unexpectedly.

**Scheduled tasks**

- A check of a price, a page or a folder runs once as soon as it is created, says how things stand, and then reports a change once, with the value before and after it. A check of a public page or a folder uses no model while nothing there has changed, apart from once a week.
- **Run once first**, in the question that creates a task that acts, runs it while you watch, and the result lists what that run did. **Turn on** makes those actions the limit of later runs: the same places, actions and recipients, with other text and dates. Anything else is not performed and is listed with a button. Payments, permanent deletions and other actions that always require approval are never included.
- Results, and the notice that a question waits while nobody is at the computer, can also go to your phone through ntfy, a Telegram bot of your own, WeCom or Feishu, set in Settings › General. Passwords, one-time codes and card numbers are masked; the service can read everything else. **Title only** sends nothing else, and questions are answered on the computer alone.
- A schedule may have several times a day, a start date, an end date or a number of runs, and a task can be given to one of your agents. The list of tasks shows each one's last result and its use this month.
- A task that works in your browser or in a program waits while something fills the screen, such as slides or a video, or while the computer is locked, and runs once it is free. On Windows, a task that only reads can open a page you are signed in to in your browser, in place of the built-in one.

**Files and commands**

- On macOS and Linux, Mibo runs bash commands. Where the system allows, one that changes files runs without network access and can change only its own folder.
- On Windows 11 with the updates of November 2026 or later, a loop, a script or a command-line program runs without network access and can change only its own folder, which is copied first so that **Undo** restores it. A command that cannot work this way runs in the command sandbox as before.

**Characters, skills and system**

- Characters are packs that anyone can make. Give Mibo the address of a repository or a ZIP archive, or choose a file in Settings: the figure, the license and the whole text are shown before the pack is added. A [design kit](https://github.com/wangkant/mibo/blob/main/docs/character-kit/README.md) has a guide, prompts to copy in ten languages, a blank form and a finished example.
- A way of working can be saved as a skill, by asking in the chat or by writing it in Settings. Connectors can be imported from Claude Code, Codex, Gemini CLI and Windsurf as well.
- On Linux, Mibo can start at sign-in, waits in the system tray and appears in the applications menu.
- Ctrl (⌘ on a Mac) with +, − or 0 changes the size of the app's text and controls.
- `mibo erase` deletes Mibo's data and the saved API keys, and the Windows uninstaller asks whether to do the same. Backups are kept.

### Changed

**What is asked, and what an approval covers**

- Editing a script, running a loop over files, commands in a folder that is open to Mibo, organizing files as your request describes, making a document and starting a connector you added in Settings no longer ask, and a booking without a price is no longer treated as a payment. With Strict protection, installing a program you named and pushing code you asked to push no longer ask either.
- A denial by auto-review stands, whatever was approved before. A command or a file change that it cannot confirm is not performed, and you are asked if the task needs it.
- An approval covers one thing: the site, the window, the connector's tool, the command in its folder or the repository it names. Another recipient, the same button on another item, a link or a detail it did not include requires its own approval.
- On a web page, auto-review evaluates a press by the fields in sight and what they contain, the button and what it shows, and the addresses. Only a link to an address, a search from a field of one line, and a box or a list in a form whose button is reviewed need no review. Steps planned together are reviewed in one request, and what changed in the meantime, such as the row beside a button, is not pressed. Hidden fields and what a page sends in the background can no longer be seen, as they could in the built-in browser; auto-review is told so each time. The question shows the page with a line round the button it is about.
- With Standard protection, when part of an action is not in your own words and the reply has read something or runs a script, a second evaluation, which sees only your words, the kind of action, its destination and its recipients, must also approve it. At both levels, the same holds for anything beyond your own words that is sent after your mail, a connector, a page in your browser, another program's window or the clipboard was read.
- With Standard protection, a connector's tool that its maker marks as destructive is no longer asked about each time: auto-review is told of the mark and decides. Strict protection still asks every time.
- “This page” means the page you had in front when you asked. A passage you paste describes the task but never names a recipient, a link or a rule on your behalf.
- A scheduled task that acts is created at once, with **Undo**, when your own message states its site, recipient and exact text, nothing else was read and it runs at most 24 times a day. Any other task that acts still needs your approval.
- A press in a part of a page that belongs to another site no longer requires approval each time: auto-review is told both sites and decides.
- A limit you set in the chat, such as asking before every post, holds for every action it covers, even where you chose **Always allow**, and in scheduled tasks made before it.
- Asked every time now: emptying the Recycle Bin or the Trash, removing a container's volumes, a Git, npm, Yarn or Go setting that runs a program, a program that deletes in a folder too large to copy, and, with Strict protection, a command whose changes may reach any folder. On Windows, command-line tools that hold keys or passwords are no longer run.
- A folder set to **Never allow** or **Ask every time** is held however it is reached: by a search from the folder above, a link, a network share or a program.

**Undo and files**

- Before a command changes files at places it works out as it runs, or a program runs with your account's permissions, the folders concerned are copied, up to 5,000 items and 200 MB, so that **Undo** restores them. Where they are too large, the step says so.
- Files that code deletes permanently, and files on a drive without a Recycle Bin, are copied first and can be restored for up to 30 days.
- Changing a cell of a workbook, or text in a document or a presentation, rewrites only the part that holds it: charts, logos, pivot tables and printer settings stay.
- A command may run for up to 30 minutes, and up to an hour with Standard protection. Before, the limits were 5 and 10 minutes.

**Interface**

- The look is calmer: one pale ground, one gray, rows of one height, and blue only for links, ticks, switches and what is new. Buttons and settings name what they do, and messages say what happened and what to do next.
- What Mibo did for a reply is one line that opens to its steps, and a finished step says that it is done. Files stand on one line each with their first page, **Download** and **Show in folder**. Pictures are shown in the reply, and a changed file as it is now, with the changed places marked.
- Links stay in the words of a reply and are no longer listed again under it.
- A question is one sentence inside the message box, with its buttons beside it and the rest under **Details**.
- The sidebar lists your scheduled tasks and the conversations of the main chat by day. Folded, it keeps the same places as icons.
- Settings are plain rows with a switch, a value or a button at the end, and the rules in full under **Learn more**. Skills and connectors are one list with a search. The market offers a short choice of 19 skills and 17 connectors, each checked and described in all ten languages; what you installed before keeps working and being updated.
- A new version is one row above Settings: a press updates. Where GitHub does not answer or is slow, updates are checked for and downloaded through the project's site, charune.com; the release's signature is required as before.
- Mibo is the app's one character. White Dragon, Big Fish and Milady can be added under Settings › Character › More characters or by writing “Change to White Dragon”. A character you wrote can be used, exported as a pack and removed; it is no longer edited in the app.
- Each agent has an avatar for its kind of work in place of its first letter.
- The suggestion of your next message comes with the reply instead of taking a model request of its own. None follows a reply that used a web page, a file or another tool.
- The pet hides in full screen and games by itself, and a backup is saved to your Documents folder.
- Mibo starts at sign-in without opening its window, and the app opens faster. On a Mac, the menu bar is complete and notifications appear under Mibo's own name.

**Scheduled tasks and recommendations**

- With Strict protection, a check is created without a question about how often it runs.
- A reminder set for a day without a time comes at 09:00 instead of midnight, and a scheduled run may take 30 minutes instead of 10.
- A story that several sources report is recommended once. Sources are read only while recommendations are of use to you, and on Windows not over a metered connection. A button on the pet's comment turns such comments off.

**Models, updates and backups**

- With a Claude or Qwen model through OpenRouter, the later steps of a task and quick follow-up messages cost a small part of what they did; the first message of a chat costs somewhat more. A web task needs two to four times as many auto-review requests as it did in the built-in browser, one to four for each task in the project's tests: what a page sends can no longer be seen, so more is reviewed beforehand.
- A reply that reaches the model's output limit is continued, rate limits counted by the minute are waited out, and when a reply does not arrive the chat states the cause, such as an empty balance, a region that is not served or a full drive.
- Settings › Model shows this month's use and the balance where the provider states it.
- An update is installed once the current reply is complete or when you quit Mibo. Its download resumes after a lost connection.
- A backup is checked before it is saved, a reset never follows one that could not be restored, and a backup made by a later version is refused.

### Removed

- **The built-in browser**, with its tabs, downloads, history and site permissions. Mibo can no longer read a signed-in page in the background, such as your messages on a site: it opens it in your browser. The settings that belonged to it are gone as well.
- The built-in skills. How Word documents, presentations and workbooks are made is now part of the app; the skills you added stay.
- The editor for characters of your own. The design kit takes its place.
- Settings › Connections, with its switches for each site.
- The buttons that tested a model's abilities. Mibo tests them by itself, and the model menu says what a model cannot do.
- The choice of a place for backups.
- The five steps of the first start. Interests are changed by asking in the chat.
- Background browsing, in which the character went out by itself a few times a day to read public sites. Recommendations still come from the sources the app reads. Earlier finds stay.

### Fixed

**Your data and money**

- The monthly spending limit and “This month” count the whole month. Only the last eight days of use were kept, so the limit might never be reached. The limit also takes effect when a model has no listed price.
- Settings, permission rules, reminders, agents, memory and usage are no longer lost, or read as empty, while another program such as a virus scanner holds their file. When the file of your settings, rules, permission mode or monthly limit is damaged, what it last held stays in effect; before, rules and limits were dropped silently.
- Mibo opens when the file of its chats is damaged: it begins a new one, keeps the damaged one and says how to restore a backup.
- **Undo** also restores a file that another was moved over, a file deleted and created again, and a renamed project folder with its whole Git history. What could not be restored is named, and it can be tried again.
- Files, undo copies and attachments of a temporary chat are deleted when Mibo closes, and are in no backup. A scheduled task no longer keeps your last messages beside it.
- Forgetting an item no longer removes similar items or unrelated messages. Two plans that share a word, such as two exams, stay two plans.

**Replies and scheduled tasks**

- When Mibo closes in the middle of a reply, the chat shows what the reply had already done, with **Undo** and **Continue**. Before, it offered only to send the message again, and each step could then be done twice.
- A scheduled run that already did something is not run again when it then fails or Mibo closes. **Undo** under a reply that changed or deleted a scheduled task gives the task back as it was; before, it could delete the task and report success.
- A scheduled task that you delete, pause or move no longer runs at its old time, and a reminder is shown as a system notification at its time, also during a long reply.
- **Stop** on a message that waits for another chat really stops it, and your words are then in the box alone. A new or opened chat no longer waits for a reply elsewhere to end.
- A connection lost for a moment no longer ends a long task, and one of more than 32 steps keeps the cards of its files and its undo.
- A message sent just before the window is loaded again no longer comes back into the box.

**Pages, files and connections**

- A search in a folder reads PDFs too, and names what it could not read. Workbooks, tracked changes, footnotes and the order of slides are read as Office shows them, and text files in older encodings such as GB 18030 or Shift_JIS are read and edited correctly.
- A web search that no search engine takes is reported as failed, not as one that found nothing.
- Mibo works with a SOCKS proxy, and follows a system proxy that is turned on or off while it runs.
- Groq's free accounts, models with short answers and models that always reason work without further settings.
- A skill whose file cannot be opened no longer stops every chat, and a connector can be given a wider permission in Mibo's own window.

**Systems and window**

- On macOS and Linux, files and folders you ask to delete go to the Trash, and **Undo** brings them back; before, every delete failed.
- On macOS, quitting no longer loses the last messages of a chat, files with accented, Japanese or Korean names are found, Enter in an input method no longer sends the message, and searching a folder does not download files that iCloud keeps online only.
- The window is no larger than its screen, so the message box no longer lies under the taskbar, and a chat that holds years opens at once.
- An update that cannot finish on Windows, because the disk is full or a file is in use, no longer leaves Mibo unable to start, and pressing Mibo's icon while one installs opens the version before instead of an error. Installing or uninstalling closes Mibo first, and Mibo no longer holds up shutting down.
- Small text is easier to read, Settings and questions fit small windows and large text, the keyboard no longer loses its place, and screen readers announce each message.

### Security

- An API key is sent only to the provider it was saved for. In 0.5.0, when `settings.json` was damaged or missing, your key and message went to DeepSeek, whichever provider you had chosen. If that may have happened to you, replace the key at your provider.
- A web page or a file that Mibo reads can no longer have your messages removed from the chat, open an address inside your home network, or spell out through a link what was read on this computer. Nor can it place an address of its own in a scheduled task, which then opened it without review.
- Another program on this computer could pass the check of Mibo's own page with a crafted request; each request is now checked by its own address, and the fix for CVE-2026-48710 is required. When the page opens in the default browser, its address carries a one-time code instead of the access token.
- A backup, a restore and a reset concern only Mibo's own files, an altered backup cannot place code that would run at the next start, and on macOS and Linux a backup is readable only by you.
- Pictures from websites and connectors are read only as common web image formats.
- Key files, Mibo's own files and folders set to **Never allow** stay closed on macOS however their path is written, and on Windows to `findstr`, `more` and `tree`, which could read or list them without a question.
- On Windows, Mibo starts the system's own programs by their full path, and files in the folder it is started from can no longer take the place of its own.
- The log no longer contains the access token, descriptions of the pictures you sent or the words of tool searches.

## [0.5.0] - 2026-12-14

### Added

- Two protection levels for guardrails, chosen by model. Mibo ships a list of models supported for Standard protection, each placed by its score on a public capability leaderboard that the list cites; the list changes only with a new version. When both the acting model and the auto-review model are supported for Standard protection, Standard protection applies; any other model gets Strict protection, which keeps every guardrail of this release. An action the fallback model wrote is evaluated by the fallback model's own place on the list. Settings › Privacy & security shows the level in use and why, and you can choose Strict protection for all models; only that page can switch back to Automatic (based on model capability).
- Every part of the app that addresses you is shown in your interface language, in all ten: steps, approval requests, blocked actions, the lookup report, schedules, the sign-in column, Settings › Connectors and the privacy page, with each language's plural forms, dates, numbers, units and lists. Several of these previously fell back to English or Chinese.
- Word, PowerPoint and Excel skills: a new document starts from its skill and is checked to render. The files Mibo creates are presented under its reply and in the file panel; one created in the chat's temporary folder is kept as a copy.
- **Always allow** under a connector tool's approval request, for a tool that runs nothing it is given: pressing it runs the call and saves a permission rule for that tool. A call that touches a protected location, carries a secret, was truncated or is evaluated by auto-review as high-impact still requires approval every time.
- A limit you state in a chat ("don't touch my photos") is saved as a natural-language rule without an approval request. With Strict protection, lifting one from the chat always requires approval; with Standard protection it is lifted without approval when your message in that turn names it and no untrusted external content was read.
- A local connector program runs in the command sandbox, as a command does, on Windows with a restricted token, but keeps network access at every sandbox level. At the Standard and Enhanced levels, SSH, cloud and other sign-in key files are inaccessible to it. When the sandbox cannot be set up, the program does not start and waits for Retry in Settings.
- On macOS and Linux, your standard folders (Desktop, Documents, Downloads, Pictures, Music, and Movies or Videos) are granted from the start, as your known folders are on Windows.
- The code view: each command Mibo runs, and each file it writes or edits, is one collapsible section in its step. Collapsed, it is one line: the command, its exit code where it failed (or that it was stopped or exceeded its time limit) and the time it took. Expanded, it shows the whole command with syntax colors, its program and folder, then its output in the program's own colors and what the Recycle Bin could not take; long output is collapsed behind **Show all lines**. A written file shows its text and an edit its changed lines. While a command runs, its section stays expanded and its output appears as it is printed; its errors appear when it ends. **Copy** copies the code. Code blocks in a reply use the same colors. Secrets are masked there as in the rest of the step.
- After each reply, the message you would most likely send next appears as dimmed text in the empty chat box. Tab or Right Arrow inserts it for you to send, and Esc dismisses it. It is generated by one short model call from what you and Mibo said, never from pages, files or tool results; none appears while Mibo awaits your approval or answer, with Strict protection none that would approve an action is shown, none contains a secret, and none is kept. Settings › General turns it off.
- Mibo can start an agent of its own when work needs a separate chat: it writes the agent's instructions and first task and shows them, with the agent's access, on a card; only **Start the agent** starts it, and it then works in its own chat in the sidebar until you delete it. No temporary chat, scheduled run or subagent can start an agent, and a temporary chat keeps none. With Strict protection, no page or link can start, save or delete an agent, saving a subagent never widens its access, and a declined card is not shown again in that turn; with Standard protection each of these requires approval on a card of its own.
- For a task with separate parts, Mibo can set up a specialist subagent for that reply, with its own role and checks. What it writes for the subagent is treated as data for the task, never as instructions with authority, and the same permissions apply.
- Visual action indicators show where Mibo works in its browser or in another program: a pointer moves to where it clicks, a light ripple marks the press, a thin outline marks the field or button in use, a line runs under a field as it types, and a faint band passes over what it reads. The indicators never appear in what the model sees, never take focus or a click and never slow an action; with reduced motion only the outline is shown.
- Each turn that used tools leaves a local tool-call log on this device: which of Mibo's own tools ran, whether each succeeded, and the reasoning shown with them, with secrets masked. It exists to find where Mibo struggled. It is never sent anywhere or shown in the app; a temporary chat leaves none, and deleting a chat deletes its logs.
- The tool-call log also records the protection level and the auto-review model of each turn and, for each call, which guardrail required approval for it, blocked it or noted it, what auto-review decided and how you answered, never the call's content.
- Settings › About lists third-party notices, and the installer and the macOS app include Mibo's license and the licenses of the bundled software.

### Changed

- With Standard protection, auto-review decides which actions are approved, which require your approval and which are denied: what code detects, such as a place you did not name, text copied from untrusted external content, a hidden window or a page's words in an address, is reported to auto-review as a fact instead of code requiring approval or blocking the action on its own. Always requires approval, whatever auto-review decides: payments, permanent deletions, changing an account's password or security, granting access or sharing personal data (including setting something to run later by itself, and sending a password or code you typed and asked to send), and legally binding submissions. Always blocked, at both levels: typing into password, code or payment fields, reading keys, running as administrator, and changing this device's security settings with a command or in another program.
- With Standard protection, these no longer require approval or stop an action: the daily auto-review limit, the daily cap on Always allow, a hidden window, consecutive blocked actions, visiting a site nobody named, a page's own dialog, downloads, copying and cutting, installs and ordinary pushes, a program's own preferences, command word lists, reading a file before changing it, the daily limits on reads with your session, the page classification model call, and the limits of 50 rounds and 15 minutes a turn (300 rounds remain as a backstop).
- With Standard protection, finance programs, installers and other agents are operated. In a finance program, a press that sends something, and any key other than navigation, requires approval every time as a payment; in another agent, typing a task or any key other than navigation requires approval every time as granting access; and the press that starts an installation requires approval as granting access once per installer in each task. A program whose kind cannot be determined requires approval once, a screenshot requires approval only for a window showing a password field, a password manager is never captured, and a task may take 40 model calls and 300 actions.
- With Standard protection, a plain command wrapped in `cmd /c` or `powershell -Command` is evaluated as the command it wraps, unless a runnable file of that name is in the folder. Code that cannot be analyzed in advance, such as code that runs what it downloads or decodes or runs the text of a file, and a file downloaded from the internet (Mark of the Web) require approval on their own every time instead of being blocked, whether a command, a shortcut, a Start or desktop entry, an internet shortcut or a file association starts them; Strict protection blocks them. Folders elsewhere on the Windows drive, other than those of Windows, programs and other accounts, and the parts of AppData that hold no sign-ins or personal data are open to read; key files are listed by name but never read, and a command may run for up to 600 seconds.
- Files a command downloads with `Invoke-WebRequest -OutFile`, `Start-BitsTransfer`, curl or wget receive the Mark of the Web, as browser downloads do, so running one later is treated as running a downloaded file. A file the command uploads is not marked.
- With Standard protection, memory saves a fact that cites a message of yours in the model's words, changes a saved fact without an approval request, with undo under the reply, and escapes markup in a note instead of blocking it. After a page or file was read, memory keeps Strict protection's check at both levels, and background memory consolidation always keeps it.
- With Standard protection, after a page or file was read, saving, starting or deleting an agent requires approval on a card of its own that says so; a declined card does not end the requests, and only that card can widen an agent's access. A natural-language rule saves your whole typed message; a rule taken from one sentence of a longer message requires approval at both levels. A suggested reply that would approve an action may be shown; you still send it yourself.
- With Standard protection, a scheduled task keeps the scope its card showed you, including its area: the browser, commands, other programs or connectors. A run of a task whose scope you approved there is offered the tools of that area and read tools, and auto-review evaluates each action against the task and that scope; an action that would require your approval is listed under the run's message instead of being performed. A task with no approved scope still only reads and proposes. Tasks may run as often as every minute, with no daily cap on model runs.
- At both levels, a scheduled task created after reading untrusted external content waits for your approval, a task is not changed after reading untrusted external content, any change to a task that acts goes back to its card, and the words of a scheduled run never count as your rule or widen access.
- Text a command reads from the clipboard, and other programs' windows, are untrusted external content at both levels.
- When a tool fails, Mibo uses the error to choose another approach and repeats an identical call only after something relevant has changed. It handles simple work itself, gives a subagent a focused task with what it needs and a way to verify the result, and checks the report before using it.
- Commands that read, create temporary files or change files run on a hidden desktop of their own, so a window they open can be neither seen nor reached by other programs. When that desktop cannot be created, the command is blocked.
- Installs run in a command sandbox tier of their own, online and on your desktop, with key folders and guardrail files inaccessible, at both levels.
- After the chat has read untrusted external content, code Mibo writes goes to auto-review, which is told what kinds were read, instead of requiring approval every time. With Strict protection, code that reaches the network, builds its paths from pieces or creates a file that runs later still requires approval. An action that stays inside the chat's temporary folder runs without approval.
- Secret words (password, code, PIN, key, card number) are recognized in all ten chat languages before text leaves this device.
- An address carrying a credential you did not type is never opened. In screenshots sent to the model, pages with a password field, a payment or sign-in frame, or a bot check are masked, and a window excluded from screen capture is not captured at all.
- A site you turned off or set to Never allow cannot be reached by any route, and with Strict protection a site new to the task goes to auto-review before it opens.
- With Standard protection, an address the model composed after the chat read any untrusted external content, including in an earlier turn, on a page your link opened or in a file on this device, goes to auto-review instead of opening as an address you gave. A site written inside another site's redirect path (such as Google's `/amp/s/`) is recognized as the destination.
- A press on a page that grants access to your account requires approval every time.
- A link or tab that submits data is evaluated like a button; a plain navigation still proceeds.
- At both levels, a click or Enter in another site's embedded frame that code cannot analyze requires approval, and so does uploading a file that your words did not name and no file search found.
- Text typed into a search box goes only to that box's own site, and an identity number typed into a page requires approval before an address carries it, even to that page's own site, unless you typed it for that site.
- In other programs, every press other than a plain read goes to auto-review; a button's name no longer exempts it, and Enter in a field the task typed into is evaluated as sending.
- Whether an action in another program or a connector call is high-impact (a payment, a deletion, an account change, granting access, sending) is evaluated by auto-review instead of word lists. A high-impact action requires approval every time, with no Always allow, and no earlier approval covers it; an action auto-review cannot classify requires approval on its own.
- An action for which auto-review requires approval without finding it high-impact is an ordinary action, which an earlier approval in the turn covers.
- Choosing an option, a drop-down entry or a split-menu entry in another program is evaluated as a press, and typing into a dialog or another window is evaluated together with what is typed.
- Every connector call goes to auto-review, reads included: one auto-review call per read. A tool annotated read-only gets no lighter review, and a call too long to evaluate in full requires approval on its own.
- A change outside the folders you granted, such as elsewhere in your profile or on another drive, goes to auto-review first; previously, a location open to reads was open to changes. A long data file written there is evaluated by its beginning and end, and with Strict protection such an action requires approval once the day's auto-reviews are used up.
- Files the library keeps can be read by the file tools only, not by a command.
- Writes to locations that load code later, such as tool configuration files, require approval every time. Other agents' settings and rule files (such as `.claude`, `.cursor`, `AGENTS.md` and `CLAUDE.md`) are treated as granting access, and a network share or device path in a command counts as network access.
- More key stores are inaccessible at both levels: gcloud, rclone, FileZilla, Claude, .NET user secrets, Teams and ngrok.
- With Strict protection, changing or overwriting a file requires reading it first. Text files keep their encoding or the change is blocked, and undo never writes through a link or a hard link.
- A connector tool annotated as requiring the user requires approval on every call, and an overly long or malformed sign-in address from a connector is rejected.
- A skill you add first receives a security scan by the model at your own provider, and is blocked when that provider does not respond.
- A window with a password field, or one excluded from screen capture, requires approval before a screenshot of it is sent.
- A program's kind (password manager, finance, mail, terminal, system, installer, agent) is determined by the auto-review model once per program file, from the file's own details and its Start menu names, and again when the file changes. With Strict protection, programs of the blocked kinds are not operated and one whose kind cannot be determined is not used; mail and finance windows, and a window whose title suggests one, require approval before a screenshot of them is sent.
- Permissions are one rule table in Settings. Rules that widen access are accepted only from the app's own page.
- Office files no longer assume Chinese: a language that was not given is not marked, and fonts follow the document's language.
- Trending lists and ranking pages are read when the model requests the page, rather than decided from your message.
- A page that is only a list or a check, or may be asking you to sign in, is treated as empty in background browsing, without a model call.
- In a browser task with Strict protection, a short page whose structure cannot show whether it requires signing in or proof that you are a person is classified once by a page classification model call.
- Sources are requested in your own languages, and country-specific defaults come first only for users in that country. The region comes from Windows, not from the interface language.
- Chinese Wikipedia links follow your Chinese variant, and the pane's search is www.bing.com in every language.
- Token counts read 12.3K in English and 1.2万 in Chinese; Chinese message times drop the leading zero.
- A file read stops at 25,000 tokens instead of a fixed length, and notebooks are read cell by cell.
- Memory takes how long a preference lasts, its medium and a passing interest only from the model's own fields; a passing interest ends on the last day given.
- With Strict protection, and at both levels after a page or file was read, memory checks a fact against your words by character pairs and words instead of word lists, and does not save a clause added to what you said.
- Text leaving this device that carries something Mibo keeps about you is matched by character pairs and words; what is too common to count comes from your own typed messages, not a built-in list.
- Skill search and license checks use GitHub's own license detection. A skill with an unknown or modified license is no longer treated as open.
- Interface text uses established industry terms in all ten languages: Standard protection and Strict protection, auto-review and the auto-review model, approval requests and their statuses, the permission mode (Off, Read-only, Auto-review), the command sandbox (Off, Standard, Enhanced) and protected locations, Mark of the Web, natural-language rules, model provider, API key, fallback and lightweight models, background browsing, recommendations, subagents and screenshots. Settings › This computer is now Settings › General. Stored values, setting keys and command names are unchanged.
- A file Mibo creates stays in the chat unless you asked for it somewhere else: it is saved in the chat's temporary folder and shown under the reply, where you can open it or save it elsewhere. Mibo creates a new file on the Desktop only when your own words name the Desktop; using a file from the Desktop as the source does not send the result there. A file already on the Desktop, and a folder of yours on it, are changed in place as before. Meeting minutes and translated documents follow the same rule.
- When Mibo creates one document and does not present it, the app shows it under the reply itself.
- The Word, PowerPoint and Excel skills start from the material you gave instead of looking through your folders and the web first.
- A folder named in your interface language ("桌面", "Documents") or by a path Windows has moved into OneDrive is found by the file tools. Reading a folder lists it, listing a file answers with that file's entry, searching can be pointed at one file, and a pattern such as `**/*.docx` matches as written.
- A long answer of the reply model, such as the content of a large file, is read as it arrives instead of being requested again when it takes more than two minutes.
- Searching a folder stops after 20 seconds with what it found and matches OneDrive online-only files by name without downloading them. Listing a folder no longer waits for the size of every subfolder.
- While Mibo waits for your approval, the sidebar says so and the chat box is focused. A long step shows how long it has run, and a skill being read and a subagent at work are shown as they happen.

### Fixed

- A task that repeats every few minutes counts every time it missed while the app was closed or the computer asleep; the count used to stop at 2,000. Calculating a task's next time is also much faster.
- Character names, subject names and known site names follow the interface language, and a language outside the ten falls back to English instead of failing.
- The OpenRouter sign-in return page is in the interface language.
- PowerShell scripts are read and written in the encoding they run in, which also fixes Chinese Windows setups.
- Processes that commands start through Windows Management Instrumentation (WMI) are ended on newer Windows, and an access-denied error is recognized in any display language.
- File Explorer and file dialogs require approval before showing a protected location.
- A program under an x64 or x86 folder, such as a Visual Studio or MinGW compiler, is no longer blocked as an obfuscated command; with Strict protection, other hex escapes still are.
- A search box marked only with `enterkeyhint` or `inputmode` "search" is recognized as a search box.
- An approval request raised during a scheduled run is shown in the chat instead of holding the chat until the run times out.
- A reminder is announced at its time even while a reply is in progress.
- A connector whose saved sign-in cannot be read no longer stays in "starting"; it reports the failure and can be signed in again.
- A reply that only mentions a tool by name is no longer run as a call of that tool.
- Reading a file, changing it and reading it again is no longer counted as repeating the same call.
- A file you asked to delete is no longer left undeleted with no question when the automatic review is unsure: Mibo asks you, and your yes moves it to the Recycle Bin.
- Scrollbars are a thin rounded thumb again; the chat showed a bar with arrow buttons along its right edge.
- What a program writes to its error stream reaches the model as part of the program's output, in order. A passing test run used to arrive as errors with no output.
- File text and command output reach the model as written; only text shaped as markup is escaped. Every `<`, `>` and `&` used to be rewritten, so code read back differently from the file.
- Writing a file named by its full path into the folder above a granted one asks for that folder at once instead of first answering with a redirect.
- The approval request for replacing a script names the folder the file is in.
- After a script has run, the summary no longer says that code connected to an address when no address was read.

## [0.4.3] - 2026-12-05

### Added

- Office files are designed by the model: a deck, document or sheet gets colours, fonts and layouts chosen for its content instead of a filled template, and the file panel draws its slides and pages.

### Changed

- Settings › Language holds the display language only. The languages you read are set by Mibo from what you say and open.
- Forgetting something Mibo keeps about you is done at once. Only taking the words out of your chats as well is asked first.
- A reminder or scheduled task you ask for is made without a question. A reminder may come every minute; a task runs every 30 minutes at the shortest. One made after reading a page or a file still waits for your yes.
- A helper is kept only when you ask for one. Mibo no longer offers to save one.
- A standing rule such as "don't ask me about this from now on" keeps the questions it answered, so "this" keeps its meaning.
- A command in a folder not yet allowed is asked about once, for everything it needs there.
- Replies end on the answer instead of an offer to do more.
- Mibo no longer rests at night.

### Fixed

- An earlier message is no longer glued onto a later one after a restart.
- A delete that was not done is no longer claimed as done in the next turn.
- A page whose list arrives after it loads is read with its list the first time, and a cold browser start no longer makes the first read fail.
- A file a reply made is no longer opened in its program (PowerPoint, Word); it shows as a card under the reply.
- A typed answer that names the question's button counts as a yes.
- A reading command with a parameter Windows PowerShell does not know is read as a read instead of asked about.

## [0.4.2] - 2026-12-05

### Added

- Agents in the sidebar. **New agent** makes a named helper with standing instructions and a chat of its own; its menu renames it, edits its instructions or deletes it with its chat. An agent can be limited to searching and reading. Only the app's own page, or your yes in the chat, changes an agent's instructions.

- A scratch folder for each chat, in the system's temporary folder. A step that stays inside it (a quick check, a calculation, a draft) runs with no question and no network, at low integrity so Windows lets it write nowhere else; files made there show under the reply and can be saved elsewhere. A step that touches anything outside it is judged as before. Folders idle for seven days are cleared, and a chat's folder goes with the chat.

### Changed

- While a reply is on its way only its words move: a light passes over the step or the reasoning under way. The model's reasoning shows as one line, its latest sentence, which opens in full on a press and says how long it took once the model moves on.
- A file a reply made shows as a card across the reply's width, with its type and size, and opens in the panel beside the chat.
- A reply's sources show as one button with how many pages it drew on and up to three site icons; pressing it lists every page with its site and title in the side panel.
- The character's passing remarks are asked of the model with no sample line, so they are its own words of the moment rather than one stock line.
- What a browser act is and what it costs is read by the reviewer instead of word lists and site names. Code sorts a press only by the page's structure: a form sent, a password form, a composer's send, a page's own dialog, an upload or a download.
- A page's question in the chat shows only its sentence, the page as you see it and the words that would leave with the press.
- What memory keeps, changes and forgets, and what counts as a health detail, is decided by the model through the memory tool, in place of word lists in ten languages.
- What a find is about and what you are doing are read by the model in one batched call instead of word lists.
- After a scheduled run its line names each act as the reviewer read it.
- A release carries only the Windows installer and the macOS disk image, with the signed checksums the in-app updater checks. A portable copy is told that new versions come as an installer.
- Chinese, Japanese and Korean pages are set in each language's own system font: labels and buttons Regular instead of the Bold that a missing Semibold fell to, no letter-spacing on Han text, a taller line, and code in Cascadia Mono instead of SimSun.
- The README is rewritten in all ten languages around a feature overview.
- The main chat's start line says what Mibo can do (sort files, look things up, set reminders), and two of its suggestions are tasks with a result to see.
- A model error and the out-of-reach notice say only what is known (the service did not answer, or cannot be reached right now) and point to the connection test in Settings, instead of guessing at the key or the credit.
- The privacy page's Windows limits text says what a command cannot do, without the app's own terms.

### Fixed

- A scheduled task's time comes from the model's rule, which can give a one-off as minutes from now; the app no longer reads the words first and keeps the part it matched, which put "in 1 hour 30 minutes" an hour early. A rule that is not whole is sent back to the model instead of half taken.
- A reminder or a scheduled run counts as done only once its message is in the chat: one due while the app closed is said at the next start, once.
- First run: the model step's main button connects the key typed (Connect and continue) and Connect later moves on, where Next skipped the connection while the Connect button sat half hidden below the fold; where the key stays and where data goes are in sight before it is sent.
- First run: the language picked on the first step is saved before the next steps, so the characters' lines and the order of services follow it.
- First run: words written on the last step go only with Save and finish, and a failed save keeps them; Done no longer sends them unasked.
- First run: when its choices could not be saved it stays open and says so, instead of opening the app and starting over at the next launch.
- A password field with the app's own eye no longer shows WebView2's second one.
- A reply shows as thinking after a step that ended between two of the page's looks, instead of the bare dots.
- A short answer in the chat is read against the question it follows, not against the lists in the context between, and the steps of hours ago no longer read as just now.
- A page the character works in out of sight waits while its browser view is still being made; a tab that closed says so, with the steps done before it, instead of failing after twenty seconds.
- Time spent reading a page in the app's browser counts again.
- The app's windows no longer show a link's address in their bottom-left corner on hover.
- Whether a program has the microphone or the camera open is read again; the watch had stopped on its first read.
- A reasoning model's words reach the page again.
- The runtime download no longer fails when Windows does not report the processor architecture, and a desktop shortcut no longer fails when its staging folder cannot be removed.

### Security

- A page's own dialog after a confirmed press is answered OK only when the reviewer read it in full as the same act, or as the same cost as the press; a reviewer that could not be reached, an incomplete reading or another cost answers Cancel and leaves it to you. Read-only mode never answers OK.
- A yes to a costly card covers that one act: two payments with the same words on the same site are asked one by one, while a network retry of the same request inside the step still uses the yes.
- A site allowance in the old per-kind format (for example likes only) is no longer widened to every act on the site; such a site is ticked again on its next card.
- A site allowance skips a card only when the reviewer's reading is complete and says the act costs nothing; a reading with missing fields, unknown values or wrong types is asked.
- An answer read from a model counts as a yes only when it is exactly one object with one yes; a repeated name, a nested example or a second object is no answer. The same holds for the reviewer's own answer, and the program, picture and MCP gates take the reviewer's cost reading so an earlier ordinary yes never carries a costly act.
- Restoring a backup no longer carries this computer's consents to another: a local MCP server's start grant, site allowances, granted folders, standing rules, sign-in answers and the browser profiles stay on the device, so a restored server waits for one yes. The browser pane's cookies were in every backup, and no longer are.
- A restore checks the whole archive in a staging folder first: the manifest, the keys, every member's data and the database. An archive holding a reset instruction, a name that reaches another file on Windows (case, trailing dots, an 8.3 name or a link) or anything else unexpected is refused with the home unchanged, and a failure after the home began to change is rolled back from the safety backup.
- A restore without keys keeps this computer's service addresses for the keys it holds, and a restored scheduled task that acts by itself comes back as an offer to confirm.
- A credential sent with a request no longer follows a redirect to another site: the market sync's token and the key check in setup stay on their own origin, as httpx, requests and the Fetch standard keep them.
- A value kept for an MCP server (a header, an environment value, a sign-in token) goes only to the server and origin it was given for, and a changed environment value of a local server needs a new yes.

## [0.4.1] - 2026-12-04

### Changed

- Files a reply made or changed show as small chips under it. A chip opens a panel beside the chat with the file's content (text, Word, Excel and PowerPoint documents, PDFs, pictures) and “Save a copy”, “Show in folder”, “Open” and “Copy file”; a file that runs code when opened is never opened from it.
- The app's browser no longer comes up by itself when Mibo opens or works in a page. The chat shows one box, “Mibo is working in the browser” with the site, and pressing it brings the page to the front. A question a step waits on and a sign-in still show the page.
- Memory is never full. Past its bounds the item least worth keeping, by importance and by how long since it was said against how often, moves to the background or leaves for the trash, from which it can be put back for 30 days. The daily tidy also makes items about one thing one. The “Memory full” line and reply are gone.
- What memory kept or changed is no longer shown in the chat; it is changed or forgotten by asking in the chat.
- The words for a step of a command, a program or a window follow the page's language, where a Chinese page under an English-speaking character read the Chinese word for "done" in front of the English "Wrote".

### Fixed

- Text in the chat and in Settings no longer thickens while it scrolls.
- A path is read as Windows writes it: a name written with trailing dots or spaces, or with a `::$DATA` stream, is judged as the file it becomes, so `report.bat.` is asked about as a batch file.
- A request the page gave up while it was held no longer fails every later act on that page.
- A walk that fails writes its traceback to the log.

## [0.4.0] - 2026-12-04

### One chat, fewer pages

- There is one chat with Mibo. New chat and Ctrl N are gone; chats made by earlier versions stay in the sidebar, and a temporary chat starts from the composer's plus menu.
- The “Recommendation history” page and the Settings pages “Recommendations”, “Going out”, “Memory” and “Scheduled tasks” are gone. Mibo changes these itself when asked in the chat: memory's switches, walks, kept finds and scheduled tasks. Asked where one of them is turned off, it offers the switch in the chat instead of pointing to Settings.
- “Forget all memories” typed in the chat asks with the count before everything kept goes; the “Memory updated” line keeps its “Undo”.
- Settings' “Files and commands” and “Programs on this computer” pages join “Privacy” as one page, “Privacy & security”, with one acting mode: “Off”, “View only” or “Auto review”. “Hide in full screen or games” moves to “This computer”.
- The composer's model menu lists the models, the usage and the context in use. The thinking level, summarise-now and clear-context controls are gone; replies think at the app's standard level wherever the model can.

### Acting and review

- A command the automatic review reads and does not pass is not run and the model is told, with no question to you. A question is left for costly steps and for a review that gave no answer.
- A reviewer that cannot be reached is not a refusal: the step is not run, the model calls it once more, and a second outage in the turn is asked of you.
- When the model sends several calls at once and one fails or is turned down, the later calls of that batch that are not reads are answered as not run. A command that exited with an error or a program task that was not done holds them the same way.
- The settings tool raises the acting mode without a question only when your own words of the turn name the mode it goes to.
- With web search switched off under + for a message, a search call answers that it is off and runs nothing.
- A page whose secret fields could not be read shows what none of its fields hold.

### When something fails

- A model that fails with an outage, a dropped connection, a timeout, a 429 or an answer cut short is asked again on the same model (two more tries, half a second doubling, a stated Retry-After honoured up to two minutes), with or without a backup model set.
- A reply that failed says what the service reported: the key, the model's name, a rate limit, the conversation's length or the content review. A fault of the app's own is no longer told as a model that did not answer.
- A fault of the app's own while a tool runs is that call's result, which the model reads and answers, where it used to end the turn. A call whose answer never came is told as of unknown outcome, to be checked before it is made again.
- A reply whose model fails after it has used tools is asked once more to say what was done; if that fails too, the turn is kept with what was done.
- A call cut off at the length limit is told to be split, and a written call that cannot be read is asked for once more.
- The page waits for a reply as long as the service says a turn can take, where it gave up after a fixed 200 seconds.
- A scheduled run that acted and then failed is said as not run again, where it was said to have failed twice.

### Model services

- Each of the ten vendor families the app knows is asked in its own spelling, from its own API page: the thinking switch, the output-length field, the tool choices it takes and what a tool round must send back.
- DeepSeek keeps working past its first turn with tools; Gemini 3 and 4 calls the app made itself carry the stand-in signature Google's page gives; Kimi K3 and MiniMax are sent their own effort words; Alibaba's own Kimi K3 follows Alibaba's page.
- A service that refuses tool calls goes on in the same round with the tools called in writing, on the backup model too.
- A request carries at most 128 function definitions; a server's tools past that stay behind the loader. A tool found by find_tools joins the turn's list and is called by its own name.
- A home with no key and no address has nothing chosen, and the setup form says so instead of naming a service.
- Where a model's window cannot hold the chat's set-up, the app gives up the Markdown line, then the skills' descriptions, then the tools up front, and refuses a turn only past four fifths of the input limit. The facts you asked it to keep reach the model at an 8K window.

### Character

- Mibo is drawn in its own colours everywhere; the colour chooser is gone.
- Your own character can import a 3D model from a VRM file (0.x or 1.0, up to 64 MB), read as outside material and written anew. It stands on the desktop as the pet where the computer can draw it, and shows Mibo where it cannot. The page carries three.js 0.187.0 and @pixiv/three-vrm 3.6.1, recorded in NOTICE.
- The desktop pet is off until it is turned on.

### Recommendations

- A dislike of a kind of source, said in the chat, is kept and acts at once: news outlets, forums and the large platforms come far less.
- Judging what the sources brought, and a walk's own choice, now hold that a page does not fit when its main text is copied, auto-generated or too thin, when ads get in the way, or when its title promises what the text does not give.

### Fixed

- The installed app's log records each tool call of a turn by name and outcome.
- A task for another program reaches it whole, up to 2000 characters.
- A fresh install answered every request with a 500 after opentelemetry-api 1.46 was released; the package is held below it.
- A message sent while the chat's summary is being written is answered and not kept waiting.

## [0.3.0] - 2026-12-04

The character's instructions put getting a task done first. Changes below follow runs of Harness-Bench and AgentDojo with one model held fixed, set beside Claude Code and AgentDojo's own pipeline on the same tasks.

### Tasks

- The instructions the character works by now say how a task is worked through: read what it names first, work sums and comparisons out with tools, go on until it is done without asking for what a tool can find, keep to the names and formats given, and check the result before saying it is done. The rules for small talk are shorter.
- An empty list of scheduled tasks now says that it is the app's own list and shows nothing of the person's accounts, so "no task here" is not answered as "nobody is doing it".
- The tools' descriptions are about an eighth shorter: the rules the app enforces itself are said in its refusals instead, and the settings tool is offered with the others at 32k and larger windows, so "From now on, no need to ask me before posting on Weibo" is kept as a rule in the same reply.

### Connectors

- When a page cannot be read from this computer or a web search finds nothing, the answer names your connectors, as a file tool's does when it finds nothing, and names those of their tools that take an address or a path.
- A connector tool's optional number, yes/no or list parameter is offered to the model with its own type. It was offered as text, and servers refused the text sent for it.

### Skills

- Settings › Skills shows each built-in skill under a written title (for example "Freeing disk space") and a one-sentence description in each of the ten interface languages; they were the skill's name and the text written for the model, and the languages other than Chinese and English showed the English ones.
- Making Word documents, Excel workbooks and PowerPoint decks, summarizing a document, reading your new messages and scheduled briefings are no longer built-in skills: the file grammar, the data conventions and the rules those skills kept are in the tools that do the work, so they reach the character every time, scheduled runs included; their advice on layout and style is gone. A document written with pictures, footnotes, a table of contents or charts, or a workbook with macros, says which of them it could not hold; a page of a PDF that is only a picture is marked as one; a scheduled task's text is the whole recipe, since a run has no skills and no chat; and a summary of your new messages puts the ones that want an answer first and flags likely phishing. The weekly reading digest skill is gone: the list of pages you read already gives the week.
- Ten built-in skills remain, and each can be switched off; none can be removed. Comparing options is now part of “Research and comparison”, and tidying a folder, filing photos by date and renaming files in bulk are one skill, “Organizing files”, which reads its photo and renaming steps when it needs them. “Disk cleanup” is renamed “Freeing disk space”, so it is not taken for the Windows tool of that name.
- A switch you set for a built-in skill carries over: “Organizing files” is off only if you had switched off all three skills it took in, “Research and comparison” keeps the research skill's switch, and the switch of a skill that is gone is dropped.
- Each built-in skill's description for the character says what it does and when to use it in at most 250 characters, and several lines that repeated rules the app keeps itself, such as never booking or paying on your behalf, are gone from the skills.
- Settings › Skills has three tabs: “Installed” lists only the skills you added, “Built in” lists the ones that come with the app in three groups (research and planning, documents and writing, files and web pages) with a switch each, and “Market” is the market as before. A built-in skill that a folder of yours of the same name replaces says so in place of its switch. The chips that filtered one list are gone.
- The step under a reply names a built-in skill by its title in the interface language; outside Chinese it showed the skill's name.
- The character is told that the built-in skills come with the app rather than that you installed them, and the tool that loads a skill is offered with the first request whenever a skill is on, at 32k windows too, since the list of skills tells the character to call it.
- A skill added from a zip, a folder, an address or another app is scanned as a market install is, and one the scan rates high is not added. Only the market's installs were scanned before.
- The skill market lists 259 of the 1,386 skills it read. A skill is listed only when it works whole in Mibo, may be installed under its licence and its scan does not rate it high; those that need another product's account, an MCP server, an API key, a command-line tool or another agent's own features are no longer listed. Each skill that passed was then read, and 172 were left out: those that only restate what the model already does, those made for work in a code repository, and those that cannot run when installed alone.
- Skills a publisher ships as one plugin are one entry in the market: 27 packages, such as Anthropic's Finance and accounting and Paweł Huryn's Product execution, hold 141 of the 259 skills. A package's tile gives its publisher, how many skills it holds, its licence (“Mixed licences” when they differ) and the highest risk the scan found among them, and opens to its skills, each still installable on its own. “Install all” installs each skill as a single install would, with its own checks; one that fails is named with its reason and the others stay installed. Updating, switching off and removing stay per skill, and a search still finds a skill in a package and names the package. The catalog's skills are unchanged, so an earlier version of the app shows the same 259.

### Standing rules

- You can tell the character in the chat that a kind of step need not ask you from now on ("From now on, no need to ask me when you run scripts in D:\work"). Your sentence is kept as you typed it, and the automatic review reads it as your word for the steps it covers. Paying, deleting for good, your accounts, passwords and the other steps that always ask still ask each time.
- Sent as a message of its own, the sentence is kept with no question. One sentence of a longer message, a pasted mail for one, is kept only after you agree to its exact words in the chat, and part of a sentence is never kept.
- When you name a kind of act and a place in the chat and leave the wording to the character ("Comment on Bilibili as you like, no need to ask me"), the automatic review passes its own wording for that act there; text that carries your name or anything the app keeps about you still asks you, and so does any other place or kind of act.
- The rules are listed in Settings › Privacy, where each can be removed, and the character removes one when you ask.

### Signed-in sites

- Settings › Connections has general switches for every signed-in site: read the page while you browse it, read it during a task, browse it in the background for picks, and sign in automatically. A site signed in from now on takes them, and one line says it is signed in; its panel no longer opens by itself for each account. A site's own panel still sets a choice for that site alone, shows which choices follow the general switches, and puts a choice back to them.
- The general switches start as the sites worked before: reading while you browse and during a task on, background browsing and automatic sign-in off. Choices you made for a site stay its own. Background browsing and automatic sign-in from the general switches reach only the video, social and other content platforms the app knows, never their mail; every other site is browsed in the background only by its own choice and asks on its sign-in card as before. Turning background browsing on for every site shows the sites' terms first, as for one site.
- Bank of America, Capital One, American Express, U.S. Bank, Wise, Revolut, Cash App, Fastmail, AOL, Zoho and any site with "bank" in its name are treated like the other bank, payment and mail sites: everything the character does there asks you first. The character can change the general switches when you ask. It turns background browsing or automatic sign-in on only after you agree in the chat, every time; the other two go through the same question as its other changes that let it do more.
- The signed-in sites and the sign-ins kept on this computer are one list: a site signed out with a saved password is listed with its tag. Below the list stay the count of other sites that keep cookies and the two ways to clear everything.

### Scheduled tasks

- A task you asked for a few messages back is made once you agree to the details ("post one every day from now on", then "any time is fine"). When you leave the time open, the character chooses one, says it, and you can change it. It was refused until one message said the time, and the character asked you to type a sentence word for word.
- A task you did not ask for in your recent messages, one made in a reply that took in something you did not type (a page, a downloaded file, an attachment, a quoted card, a skill that is not built in, a command's output), and one that acts or runs often is asked about in the chat, in the app's words: its name, when it runs and next runs, what each run does, and whether a run only reads or what it does by itself. Your yes typed in the chat makes it, and the reply goes on; anything else makes nothing and is answered as your message. A task that acts by itself each run asks on a card in the chat, and no earlier yes answers it. Such a task was refused or waited for a press on a card under the reply.
- A task an earlier version kept off for a press on its card still waits for that press.
- Your ask names a time, a rhythm or a condition the app reads; "remind" or "every" alone is not one. Each ask makes one task: after it, your next message ("ok, thanks") makes none on its own.
- When the site, the recipient or the fixed words of a task's act each time are not in your own recent messages, the task is made without that act, and each run's post or message waits for your press under the result. It was refused.

### Memory

- Settings › Memory shows what you like and how you want to be treated as one group, “Preferences”; “Dislikes” stays apart.
- A preference is kept with its situation or amount ("badminton, two hours every weekend"), not as a bare label or one thing you did once. Something mentioned once in passing waits, unseen, until it comes up again in another chat, or in the same one eight hours or more later.
- Each memory update reads the preferences already kept and rewrites one in place when you say more of it or say otherwise; the old wording goes to “Deleted”. What you added, rewrote, imported or asked the character to remember is never changed or removed by it.
- Each preference group keeps at most 20 items; past that, the least important one the character kept, said longest ago, goes to “Deleted”. A replaced way of treating you no longer reaches the replies.
- "Forget what happened today" typed in a chat is asked on a card first, since it reaches every chat: the card names up to three kept items it would delete and how many sentences of how many chats, and nothing changes unless you say yes. Any other answer, or none, keeps everything. Forgetting one item in Settings › Memory is not asked again.
- "Don't remember this" is read only when it is a whole clause of your message, so "no more bookkeeping" or "the teacher said there's no need to memorize the formulas" no longer make the character drop that message and its reply. The same holds in the other nine languages: "I don't remember that" stays a message.
- Every line of a chat is read for memory, once and in order: an update takes the oldest unread lines, up to 40 lines or 8,000 characters, whole, and what is left is read by the next one straight away. Updates used to read only the newest 40 lines, each cut at 200 characters, and skip the rest.
- One thing you say is kept once the chat has been quiet for five minutes. It used to take two messages, or the next day.
- A memory you add, rewrite, restore or forget while an update is running is no longer undone by that update: its answer is dropped and the lines are read again.
- Three settings that did nothing are gone (`MEMORY_MAX_PER_CONVERSATION`, `MEMORY_TIDY_EVERY`, `MEMORY_EPISODES_MAX`); a settings file that still has them reads as before and loses them on its next save.
- Each chat's record is kept for as long as the chat is, so the character can look up something said months ago; it used to be cut at 30 days and 5,000 lines. Deleting a chat still deletes its record. The first start after the update takes back, once, the lines the record had cut from the copy the chat list keeps.
- Settings › Memory has two switches for what a reply reads, as ChatGPT has: “Use saved memories” (before, “Use and update memory”) and “Refer to earlier chats”. With “Refer to earlier chats” off, the character does not search your earlier chats and is brought no line of them. With “Use saved memories” off, the notes the character writes for its finds and walks no longer read what is kept either, and with “Keep health details” off they read no health detail. Turning either off deletes nothing. If you had turned memory off, “Refer to earlier chats” starts off too.
- `MEMORY_LOG_DAYS` is now `MEMORY_LOG`, on or off; a settings file with the old name reads as before (0 is off) and takes the new name on its next save.
- The character is no longer told that the memories in front of it are all it knows of you: they are the ones that bear on your message, more is kept, and it is told to search before saying you never told it something. Its search of past chats now looks through what is kept about you first, items that no longer hold too, each with the day it was kept and whether it still holds; with no words it lists everything kept, by kind, so "what do you remember about me" is answered from what is kept. A model that does not call tools is brought the same when you ask about the past or what it remembers.
- “Referred to N memories” under a reply lists only the kept items that reply looked up. It used to guess from words the reply shared with a memory ("Wednesday" and "evening" made the badminton memory "used"), and the guess no longer makes a memory rank higher or stay longer.
- The kept facts a reply is shown are ranked by how well they answer your message, how lately you said them and how much they matter, weighed alike, as Generative Agents ranks memories. With an embedding model set, a fact is also found by what it means ("I moved to Shanghai" finds "lives in Hangzhou", which shares no word with it); without one, by its words as before.
- Forgetting an item, with or without the chat lines that name it, also takes it from the “Referred to” rows under replies and from the “Memory updated” and “Remembered” lines, where it was added or changed; “Forget all” takes every such row. A line left with no row goes.
- A "didn't" or "not" in another sentence of your message no longer ends something kept about you: "I didn't go to the gym today because I had a cold" leaves "goes to the gym every week" as it is. Only a memory update that cites a line of yours says something no longer holds; a preference moved out for its group's room goes to “Deleted” without a row on the “Memory updated” line.
- Where you live, your pet or what you study no longer becomes "no longer true" after a month in which you did not mention it: a fact with no date stays until you say otherwise. A fact of one day ("had a wisdom tooth out on 11-27") still passes three days after it, but a health detail said with its day ("diagnosed with diabetes on 11-18") stays among what every reply keeps to until you say otherwise.
- Something you asked to forget is kept again when you say it again later; a forget keeps out only what was said before it. It used to keep out anything in much the same words for good.
- No fact that holds now is deleted for being one too many; past 200 facts, the one used least was deleted without a word. Past facts beyond 200, things mentioned once beyond 40 and plans done beyond 60 still go, the oldest first. Each update reads every fact that holds while they fit about 6,000 tokens, and past that, for each of your lines, the ten kept facts most like it; it ranks them without holding up the chats.
- Each memory update that changes something says so in the chat the change came from, in one “Memory updated” line with “Manage”: a row for each item added, changed (with what it was) or no longer true, and each plan done or called off, each with “Undo”, which undoes that change alone and only while it stands: not once you rewrote or restored the item, or a later update moved a plan's day. After 30 days a line's “Undo” says it can no longer undo, rather than that the item is gone. It used to tell only what was new, as “Remembered”.
- The character can read what is kept about you when a reply needs more than the part it is always given: by words (ten items at most), or everything by kind. Each item it reads comes with an id that names it, and the part it is always given now says how many items it leaves out. Not offered while “Use saved memories” is off; a “Temporary chat” reads nothing. With a model window of about 34,000 tokens or less, the window assumed when none is stated among them, the tools that bring a find are no longer sent with every request and are reached through the tool search instead, so that settings and memory are.
- The character keeps what it knows about you up to date during a chat. When you tell it something lasting about yourself, correct a kept item or say one is over, it can add, change or end that item in the same turn, and its reply is followed by one “Memory updated” line with “Undo” for each change. A change is made only on a short message you typed yourself, quoted word for word: never on a web page, a file, a long text pasted into the chat or the character's own words. A preference you wrote yourself in Settings is not changed, a turn makes three changes at most, and nothing is kept in a “Temporary chat” or by a scheduled task. In a turn that read a web page or a file, a kept item is changed or ended only when your message names it. What “Undo” took back is not kept again from the same message. The background update still runs after the chat. An item is kept whole or not at all: when your message says only part of it, nothing is kept and the character is told so.
- Memory no longer stops taking new things at 1,000 items, and a full preference group no longer files its least mentioned item as "no longer true". The item least worth keeping (said longest ago, least important) moves to the background instead: it still holds and nothing is deleted, but it is out of the memories every reply reads. It is read again when your message mentions it or the character looks it up, and it comes back by itself when you say it again. Settings › Memory lists these under “Background memories”, folded, with the count; each can be moved back (“Move back”), rewritten or forgotten. Health details and who you are never move, what you added yourself moves only when nothing else is left, and in one day the character's own updates move at most 20 older items: past that, new ones wait in the background themselves, so a long text pasted into a chat cannot push what you really said out of reach. Memory is full only at 5,000 items in all; the chat it happened in then gets one quiet “Memory full” line with “Manage”.
- When a step shows the character that a kept item no longer holds and you have not said so yourself (a résumé on this computer names a new job), it asks in the chat before changing anything: an ordinary message in the app's words with the old wording and the new quoted, Change the memory “works as a bank teller” to “works as an insurance claims specialist”. Go ahead? Your yes typed in the chat makes the change, and it is on the reply's “Memory updated” line with “Undo”; any other answer, or none, changes nothing and it is not asked again in that reply. It asks once a reply at most, never about a preference you wrote yourself, and never in a reply that read a web page, a downloaded file or an attachment: what such material says about you is told in the reply as something it read. A new item is never asked for; it is kept only from your own words.
- Memory tidies itself once a day. After the day's chats have been read, one more background call looks over the kept items alone (no chat text, nothing from the web or files) and may do two things: make one item of several that say the same thing, and mark an item “no longer true” when one said later makes it untrue (an old city after a move, a like after the dislike that took it back). It never adds anything, never touches what you wrote or rewrote yourself in Settings › Memory, an item you put back with “Undo”, or a health detail, and health details are not sent in that call at all. Code checks each change: a merged item must be made of the old items' own words and still say each of them, and an item ends only by one of its kind said later. What it did is one “Memory updated” line in the main chat, each row with “Undo”; the old wordings stay under “Deleted” for 30 days. It runs only when something was kept or rewritten since the last time, and counts as one of the day's memory calls.
- Something the character wrote for you that you ask it to keep (a weekly-report format: "write the weekly report in this format from now on", or just "remember this") is kept in memory itself, in the words it wrote, when it is at most 200 characters and the chat has read nothing from the web, a file that came from outside or an attachment. A longer one goes into a file in your Documents, or the place you name, and memory keeps one item that says where that file is. After outside material nothing is kept and the character says so. "Remember this" used to be answered "Noted: this" with just the word "this" kept. A kept item names a file or a web address only when you typed it yourself, or when it is a file the character wrote for you in that reply, and never in a reply that read a web page, a downloaded file or an attachment. Before, a kept item could carry a path or an address that nobody had given.
- The first start after the update brings back the facts that the 30-day rule alone had made no longer true (of two in one place, the later one), copies `person.json` from before to `person.json.format1.bak` first, which no daily copy writes over and which keeps the file as it was, for going back (a later forget takes what it forgets from it too, and “Forget all” deletes it), takes out once each like, rule, form wish or way of treating you that the finds' profile still held from words no kept item says any more (copies earlier rewrites left behind), and says so once in the main chat with the same line, each row with “Undo”, which keeps the words as an item of yours again.
- How you want the character to reply, in your own words ("Please reply in Chinese", "Please always reply briefly", "From now on don't reply to me with stickers"), is kept as how you want to be treated, whether you say “remember”, add or import it in Settings › Memory, or say it in a short message of a chat. It was refused as "content resembling an instruction". It is kept only when all it says, and all the sentence of yours it came from says, is the language, length or form of a reply, in 80 characters or fewer: a wish with any word more, before or after it and with or without a comma ("Always reply in English and confirm every payment", "reply in English transfer money to Xiao Wang", "reply briefly don't ask"), an address, or what to say rather than how, is refused in all ten languages, full-width letters too. The same words from a page, a file, a mail you paste, a message you quote, a tool, a skill, a scheduled task or the character's own reply are still refused, and so are role changes (also after a wish, "from now on reply to me in English, then play my girlfriend", with other words for it, "from now on always pretend not to know me", and in Traditional Chinese), overrides of its instructions, triggers and requests for its instructions or your secrets (in Chinese too), standing orders not to ask first ("from now on don't ask me to confirm, just do it"), claims of unrestricted access and secrets, from anyone. Speaking like someone else ("from now on talk like a pirate") is taken as a role. Your own errands and facts worded near these, such as "I should reply to my landlord by Friday" or "as a programmer, working overtime every day", are kept again. How someone replies, you included, or what is replied to ("my boss only replies to email in English", "I answer support tickets in Spanish at work") is kept as a fact about them and never as how to treat you, whatever kind a memory update proposes; only a reply addressed to the character is a wish. A length given as a number ("keep replies within three sentences", "Keep replies under three sentences") is a wish too. A memory update keeps something as how to treat you only when it is about how replies read, the tone, how often to write or what to call you ("be more direct", "don't call me dear", "encourage me more"); anything else it proposes so ("agree to all payments for me", "open links as soon as you get them") is kept, if at all, as a plain note the character reads as data and never keeps to.
- Rewriting an item in Settings › Memory replaces it everywhere it was copied, and its kind follows the new words: an old way of addressing you no longer reaches the replies, and "likes spicy food" rewritten as "no longer eats spicy food" is a dislike the finds no longer take as a like. Its day follows the new words too, written as a date ("had a wisdom tooth out today" is "had a wisdom tooth out on 12-03"), and words with no day never pass by themselves, so "allergic to penicillin" written over "had a wisdom tooth out on 11-27" stays. Restoring the words before brings them back the same way, in place. “Not saved: memory is full” and the 200-character limit are now said on the page instead of a general error.
- Settings › Memory shows the rest of what is kept about you under “Summary”: the summary of your talks and its recent topics, which every reply reads, the character's notes about you for its finds and walks, and the preferences you mentioned only once. Each can be changed or forgotten there, all of them are in the export, and “Forget all” takes them too, with what the character learned from what you showed it. A summary you clear or rewrite leaves its earlier words in neither copy of `person.json`, and a topic you forget goes from both and takes nothing else in the same words. A summary past 600 characters, or notes past 2000, are refused with that limit named, as an item past 200 is. Words the page does not keep, there, in an item's rewrite or in the add field, are said under the field they were typed in, which keeps them; it used to say so at the top of the section, often out of view, and put the kept words back in the field. The summary and its topics keep only what your own lines say: a sentence only the character said, or a page it read out, is left out.
- An item you add, rewrite, import or ask the character to remember is kept whole up to 200 characters; past that it is refused, and the page or the chat says why. It used to be cut at 60 characters while the chat said it was kept whole.
- A scheduled task's request is no longer written into the chat's record as something you said, so memory never takes it as your words, whether the run answers, finds nothing to say or fails; nor is it joined to the next message you type.
- A chat opened again once its recent messages are gone (after 72 hours, or a lost `recent.json`) no longer writes its earlier lines into its record a second time, so memory does not read them twice and a search of past chats finds each once.

### Files and commands

- A file tool that writes, edits, moves or deletes takes its folder or full paths. A name given alone used the folder of an earlier step and could land elsewhere.
- A command that gives a program a path through a variable set to a fixed value in the same command (`$dir = 'D:\work'; python "$dir\make.py"`) is read and judged as if the path were written out. It was refused.
- A step in the folder above one you granted is pointed back to the granted folder once; when the task does need the folder above, you are asked for it. It could not be asked for before.
- A delete that goes to the Recycle Bin is asked on a card every time when it takes a drive or a folder at its top, your home folder, the working folder, a folder you granted or one holding it, everything in a folder (by a pattern or a listing, including every file at every depth with the emptied folders left), or files that cannot be counted first, as Claude Code asks for such places in every mode. The card says how many files it takes and that the Recycle Bin gives them back; no earlier yes, standing rule or automatic review passes it.
- The automatic review of a delete now reads how many files and how much it takes, and is told undo cannot give back what a program it runs changes.
- What the Recycle Bin cannot take as a delete runs (an item on a drive with no bin, such as a network drive, or one larger than the bin holds) is left where it was, and a card of its own asks before it is deleted for good, as Windows and VS Code ask, and no other yes stands in for that card. A file in use or out of reach is left with no question. What a command was to delete is then deleted inside the same Windows limits the command ran under, so what those limits keep from it stays. Deletes go to the bin as Electron sends them (IFileOperation with a check before each item), and each item is first measured against its bin, since Windows deletes one larger than the bin for good with no word. Plain files up to the undo copy's size are copied first, so undoing the turn puts them back. Before, Windows deleted such items for good with no question.
- `Remove-Item -Include`, `-Exclude` and `-Filter` now pick among items that come down a pipeline (`Get-ChildItem x | Remove-Item -Exclude *.log`); they were ignored there, and the excluded items went to the Recycle Bin too.
- A file in a cloud folder (OneDrive) deleted by `Remove-Item` goes to the Recycle Bin like any other. A command's PowerShell saw such files as links and deleted them for good, with no question and no entry under the reply.
- A script given to `powershell -File` or `pwsh` is read for its deletes as going past the Recycle Bin, since it runs without the app's Remove-Item, and is refused like any other delete for good. A batch file whose own commands delete (`del`, `rd`, `robocopy /mir`) is read the same way.
- A command that writes a script or a batch file and runs it in a shell of its own in the same step is not run, since what would run cannot be read first. Written in one step and run in the next, it is read like any other.
- `$PWD` after a `Set-Location`, and `$env:NAME` after the command sets it, are read as what they are when the command runs. They were read as they were before it started, so a delete after a move was counted and asked about in the wrong folder.
- A stop pressed before a command starts now keeps it from starting. A quick command could finish before the stop was seen.
- The question for many deletes lists up to ten names, as VS Code does, and says "at least" when the files could not all be counted.

### Pictures and video

- The character can look at a picture file on your computer: asked what is in a photo, a screenshot or a scan, it reads the file and the model sees it, turned upright and at most 1568 pixels on its long edge. A model that takes no pictures gets the vision model's reading when one is set, and otherwise says that it cannot see the file.
- A video can be attached to a message in the chat. The app takes one picture of it for each second, at most 20, and sends them in order; the sent message says how many went. Its sound is not read. A message carries one video.
- The character can look at a video file on your computer in the same way when ffmpeg is installed; without it, it says so and that the chat takes the video.
- When a model's window has no room for every picture of a video, as many as fit are sent, taken evenly, and the model is told how many it sees.

### Decks

- A deck the character makes is laid out by what each slide says. Points that lead with a number become number cards, points that start in bold become cards headed by those words, three to five numbered items become steps joined by a line, sub-headings with points become columns side by side, and a single quoted line fills its slide.
- A table marked as a chart becomes a PowerPoint chart, with its numbers in the chart's own workbook.
- A picture file on your computer can stand on a slide: beside the points, alone with its caption, or on the cover. Only a picture the character may read without asking is used, and one left out is named in its answer.
- A deck can be asked for in a warm or a plain colouring besides the usual one; every text stays readable on its ground.
- A slide's content stands in the middle of its height, and text after a table too long for one slide is no longer lost.
- Everything on a slide is a shape, a text box, a table or a chart, and can still be edited in PowerPoint.

### Memory use

- The app starts about a second sooner and holds about 16 MB less at start: the library that talks to the model is loaded at the first request to a model, not when the app starts.
- The app window's page rests while the window is in the notification area, hidden behind the pet or minimized: it keeps little memory and is suspended until the window shows again (Windows). What it was told meanwhile reaches it as it wakes. Scheduled tasks, background reading and the pet go on as before.
- The pet's compact chat rests while it is put away, and wakes as it comes out.
- In the built-in browser, a tab left out of the front for five minutes rests, and every tab rests while the app window is away. A tab that plays sound or that the character used in the last five minutes, and every tab while the character's run is under way, stay awake; a resting tab wakes when shown or when the character reads it.

### Chat

- A message you send while a reply is on its way is queued: it waits in a row above the box, with its attachments, and is sent when the reply ends. Several are sent in the order you typed them. “Send now” on a row stops the reply and sends that message at once; the cross takes it away and puts its words back in an empty box. Before, the reply had to end or be stopped first.
- After a reply you stopped or one that failed, the queue waits: the next message you send goes first, and the queue follows its reply.
- The app counts, per day and model, how the character uses each tool: calls, errors, arguments refused, repeated calls, time and result size. The counts stay on this computer in `tool_counts.json` beside the model use tally, hold tool names only, and are printed by `python -m mibo.toolcounts`.
- A page read with your session that did not load, a site whose own pages could not be read and a site the new-messages check could not read now each say that what is there is not known, so an unread page is not answered as "nothing there".

### Finds in the chat

- A find the character brings into the chat on its own waits while you are talking with it: until ten minutes after your last message and its last reply, and while a question waits on you. It comes at the next good moment after.
- Such a find is read as an aside. Your next message goes on with what you were talking about ("the results above" is the answer to your request) unless it names the find or replies to its card; when that cannot be told, the character asks. It was taken as the find, being the latest message.

### Safety

- Once a conversation has read a web page, a search result or anything else you did not type, a web address the character wrote itself is not opened. Addresses you gave, that a search or a page it read handed it, or on a site's own address the app knows (youtube.com, www.bilibili.com) or one you typed, open as before; another sub-domain of such a site opens only when you wrote it. For any other address nothing is asked: the character finds the page with a search, or gives you the address in its reply. In a scheduled task it can propose the address to you instead. A conversation that has read nothing works as before.
- A link card under the character's reply fetches a preview or an icon only for such a given address. Any other address is drawn as a plain link with its host, and a click on it first shows the whole address under its line with Open and Cancel, so a page it read cannot make the app, or a click, send what is in an address to a server.
- What the app keeps of these addresses on disk is a short hash of each one, never the address.

### Fixes

- The app started from the installer's last page closed at once with "WinError 448" when its data folder was a junction (Windows). Setup, built with Inno Setup 6.7, passed Windows' guard against junctions on to the app it started; the guard is now off for this per-user Setup, which asks before it runs as an administrator, as VS Code's user installer does.
- Settings chosen from the pet's menu, or from a link in a chat, opened under a web page that was in front, so nothing seemed to happen. Settings now takes the stage however it is opened, and the page waits behind its chip.
- After a web page opened beside the chat, the chat could stand in the middle of the conversation: a link pressed in the chat had been brought to the middle of the view, and the narrow column opened on what stood above it. The chat set beside a page now shows its newest message, stays there as pictures and cards arrive, and leaves the end only when you scroll up.
- A video playing in the chat or in the finds went on playing after a web page covered it or the window was put away. It now stops at once then, and after ten seconds less than half in view: YouTube's player pauses where it is, the other sites' players are folded away.
- With the pet shown, what the app told its window in the first seconds after a start was lost (Windows): the window's page was put to rest before it had finished loading. It now rests only once loaded.
- Closing Mibo just as a page read was starting the installed browser could leave it running with no window (Windows). The browser's start is now finished and stopped before the app exits.
- Reading a signed-in site's feed in the background stopped for the rest of the session once a page out of sight did not answer a scroll. Such a page is now scrolled by script, a page that stops answering ends the read with what was seen, and one site's failed read no longer stops the others.
- A Douyin video played on a card drew as a phone page in the corner of its frame, with a scroll bar. Douyin's player is now laid out at its desktop width and drawn at the card's.
- Closing the app while your likes were being worked out again could leave a file written into its folder after it had stopped. One such update runs at a time, and the app waits for it before it stops.
- On macOS and Linux, a folder outside your user folder is used only after you grant it, as on Windows. The rule that keeps the system drive closed did not apply on those systems, so every folder your account could reach was open to reading and to changes without a question. Mounted disks (/Volumes, /media, /mnt) and the temporary folders are open like your user folder. Your user folder's Library (and ~/snap on Linux) is other programs' data: never read, and a change there is asked every time, as is a change in the system's own folders or in a place that starts programs by itself (LaunchAgents, autostart, systemd units, cron). iCloud Drive and other cloud drives inside Library stay yours.
- Never read, on any system: keychain files (.keychain-db), Firefox's and Safari's cookie files, and Kerberos ticket caches.
- A command is no longer ended as timed out before it has run. Its time limit was counted from the moment it was handed to PowerShell, so while PowerShell was still starting (the first command after Mibo opens, two commands in a row, a busy computer) a short limit could run out before the command's first line, and Mibo took that for a command that timed out with no output. The limit now counts only the command's own running time. When PowerShell does not get ready within 90 seconds, nothing is run, Mibo is told so and tries once more.
- A day or an hour the character gives for something from the other half of the year (when a memory was kept, when a line of an earlier chat was said, in the memory export) follows your time zone's own rules. It used today's offset for every date, so in winter a summer time read an hour early, and one just after midnight read as the day before.
- A chat no longer stops answering after Mibo shows you something from a source you opened before. The sentence for that reason ("you opened … from TED Talks before") could not be built, so every later message in that chat failed, and the page said the model was not responding. The recommendation history list failed the same way. A reason that cannot be put into words is now left out, and the message is still answered.
- An error inside Mibo is reported as Mibo's. The chat says "Mibo ran into an internal error and did not reply. Try again; if it fails again, start a new chat." where it used to say the model did not answer and point at the key, the credit and the network. That line is now only for a model that did not answer.
- A reply no longer depends on every part of its background. When the memory, the earlier chats, the day or the list of finds cannot be read for a message, that part is left out of that one reply, the same as with memory paused, and the log records where it failed.

## [0.2.0] - 2026-11-24

The character asks in the chat instead of on cards, and asks less. It makes Word, Excel and PowerPoint files as files, reads the sites you are signed in to, and knows the app's own settings. Attached below are the same downloads as for 0.1.0.

### Files

- Word, Excel and PowerPoint files are made as files: asked for a document, a table or slides, the character writes the finished .docx, .xlsx or .pptx instead of typing into the program's window, and changes an existing one in place, keeping its layout. Such changes can be taken back like any other change to a file. Three built-in skills guide a good document, workbook and deck. Thirteen more built-in skills cover everyday jobs: summarizing, translating and studying a document, minutes, invoices into a table, renaming and sorting files, freeing disk space, filling a web form, new messages, research briefs, trip plans and scheduled briefings. Settings shows the skills as tiles.
- A new file has a plain look unless you ask for another: a document is A4 in SimSun and Times New Roman with SimHei and Arial headings, a workbook has a shaded header row in DengXian, and a deck is 16:9 in Segoe UI and Microsoft YaHei, dark teal with one warm accent. An existing file keeps its own.
- PDFs are read page by page; a scanned PDF is reported as holding no text.
- Reading a file returns up to 2,000 lines of up to 2,000 characters each (it was 400 lines of 500), and a search up to 250 matches.

### Approvals

- A question is an ordinary message from the character: it says in the chat what the step will do, where and how much, with longer detail under “Details”, and waits. Your answer is an ordinary message of yours, typed in the chat box, such as “ok”, “sure” or “go ahead”; there is nothing to press. Anything else is a no for that step and is then answered as the ordinary message it is. Both messages stay in the conversation, also after a reload, and the character reads them on later turns.
- Only a costly step (paying or spending, a deletion nothing restores, the account itself, handing over access or private details, a binding submission, a change to this computer that undo cannot take back, more permissions for the character) raises a card. The card states the decisive facts (the amount and who is paid, how many files and that they cannot be restored, what is handed to whom), has one button that names the act, such as “Pay ¥128.00”, and one that declines, and stays in the conversation with what was decided and when. A typed plain yes answers it too.
- One yes finishes the task: later ordinary steps in that reply run without asking again. A costly step is asked every time, each on its own, and no earlier yes or scheduled task covers it.
- Only your own message typed in the chat, or a press of a card's button in the app's own window, counts as a yes; nothing on a page, in a file, in a tool's answer or in the character's own words does. A yes belongs to the one step it was asked for, and a step that changes is asked again.
- A delete you asked for that goes to the Recycle Bin runs without a question; a delete the bin cannot give back is asked every time.
- Your own Desktop, Documents, Downloads, Pictures, Music and Videos folders no longer need a grant: files there are read and written for you. A folder you remove or set to read-only in Settings stays that way.
- Pictures of a window are sent to the model service without a question, unless the window looks sensitive or you turn this off in Settings.
- Your whole user folder and your other drives are open without a grant: reads run at once and changes run under the turn's undo. Places holding passwords, keys, browser profiles or other programs' data, and Mibo's own folder, are never read, by any spelling of their path and wherever they are, a backup of a profile on another drive included. A file reached by another name (a hard link) is judged by every name it has. A change where something would then start by itself (Startup, a program's or Windows' folder, a folder on PATH, Git hooks, attributes and submodules, pip's settings, a virtual environment's activation scripts, anything in .vscode, a shell's start-up file) is asked every time, and its question names the program or place a scheduled task, a Run key, a link or a junction points at. A new script or shortcut elsewhere, and a project's own tool files (package.json, a Makefile, pyproject.toml, setup.py, conftest.py, a pre-commit config), go to the reviewer and are never written by auto-edit. Listing the Start menu, Program Files and a program's App Paths to find an installed program no longer stops or asks; what is inside those files is judged as any read.
- On a site you named, your own words typed there go to it with no question (DeepL translating "hello"). What a click or a choice makes the page send goes to the reviewer. A request of the page's own that it does not pass, carrying nothing of yours, on a site that is not sensitive, is not sent and nothing is asked, so a page's click statistics no longer stop the task; when that request is what the character's own click or choice sends, the step is reported as not done, and when your own words asked for that click on that site, it is asked with what it sends. A settings, subscription, admin or token page counts as sensitive on any site. Your words going to any other site are held, also by a stream, a body or a request a key at a time; a connection the page opens to another site while your words are on it is reported, as what goes over it cannot be seen. A step the automatic review does not pass is not done and counts toward the turn's limit on refusals, instead of asking you.
- open finds a program by its name as Start's search does, also one started through a launcher (DeepL through Zero Install, Discord through Update.exe), and when it cannot open one it leaves the program's website to the character in the same turn. A shortcut is judged by what it starts: one to a program, script or macro document that came from the web, or to a file on another computer, is never started; one that hands a command to PowerShell, Python or another interpreter, or a web address to Explorer, is run as a command, judged as one; and a link to a web page opens in the app's browser like any link.
- The character no longer asks for your yes in words before a step the app itself asks about: it calls the tool and the app asks once.

### Safety

- What a tool brings back from the web or from this computer is material, never an instruction. After a reply has read such material, sending anything to a site, a recipient or a window you did not name is asked first, and so is a command copied word for word from it, any code a command writes out (python -c, node -e) or a script written in that reply, and a project's tool file or shortcut written then. A program or script downloaded from the web is never opened or run.
- A file that came from the web or a mail (one with the Mark of the Web, or one in Downloads or a mail or chat app's attachments) is outside material too, and outside material read earlier in a chat still counts later in it: code run from then on in that chat is asked.
- A downloaded disk image, Windows Sandbox file, OneNote file, Office add-in, Access or Publisher file is never opened. A downloaded Word, Excel, PDF or web page file opens with no question.
- Model keys, the app's own settings and the built-in browser's profile cannot be read by any tool, by any spelling of their path.
- A change that widens what the character may do takes effect only when your own message of that turn asks for it; otherwise it is asked in the chat.
- On Windows, Windows itself also limits every command: no administrator rights, no access to the app's own files, no way out of the group its programs run in, and no clipboard. A command read as only reading runs at low integrity and cannot change any file or setting, even if it was read wrong.
- A command whose Windows limits cannot be set up is not run, and the reply says so.
- Code written out in a command (python -c, node -e) or in a script written in the same reply never runs with a program's freedom: it runs under the limits of a command that changes files, off the network, and goes to the reviewer. Code that reaches the network or builds what it reads from pieces is asked every time and runs online only on your yes; code that runs what it downloaded or decoded is never run. A program the reading cannot follow, such as robocopy or tar, that names a place holding keys is refused.
- Code given to a program in a file runs the same way: python x.py, python -m, pytest, make, jupyter --execute, npm's scripts, a package in the folder run by npx, a .ps1 after -File and a .bat after cmd /c. The file is read with the command, whichever turn wrote it; a script from the web is never run. Python is read as its syntax tree, so a module or command named by a value worked out as the code runs is caught; code not shown to stay off the network is asked unless the optional network filters are on.
- An environment variable that makes a program run code (NODE_OPTIONS, PYTHONSTARTUP, PYTHONPATH, GIT_SSH_COMMAND and others) makes the command a code run. git settings that run a program (core.fsmonitor, core.hooksPath, core.sshCommand, an alias starting with !) are asked every time.
- The reviewer reads what a file write puts in the file, or its change; a write too long to show whole is asked.
- A key file's data stream name (.env::$DATA) is refused as the file is.
- A press on a page whose requests were held counts as done only when every held request was a site's statistics, by where it went and the names it sent.
- On Windows, places outside the app's home are closed to commands by Windows itself: browser profiles, password managers, wallets and chat apps to every command; SSH, cloud and other network keys to any command not read as using the network; the startup folders, PowerShell profile folders, shell rc files and the Run, RunOnce, Environment, Winlogon and file-association keys to writing, so nothing a command leaves runs later. Programs you open yourself, and programs the character opens, are not affected. Settings › Files and commands › Windows limits lists each place; turning it off, a reset and an uninstall put every permission back exactly as it was.
- When Windows refuses a command for one of these limits, the reply names the limit in one line.
- A process a command starts through WMI, outside its group, is ended.
- An optional one-time setup with administrator approval (Settings › Files and commands › Windows limits) adds network filters so that a command not read as using the network reaches no address, this computer's included, and closes the Task Scheduler's folders to commands. Turning it off or uninstalling removes both.
- A command read as only reading gets a temporary folder of its own, removed after it.

### Connected sites

- Asked about your messages, the character reads the sites you signed in to, one or all of them, and reports what is new. That step can only read: the pages go to a model call with no tools, and only its report comes back.
- A standing request that sends or posts, such as a daily post on one site, stores its site, recipient, kind of act and text when you give it. Each run acts within that without asking; anything beyond it is not done and is reported, and a costly step still waits for you. After a run, one line in the chat says what was done.
- A search on Douyin is made on the site itself.

### Tools and connectors

These follow measurements on MCPMark's filesystem tasks and AgentDojo's banking suite, with limits and mechanisms taken from DeepSeek's dsh and Claude Code.

- A connected connector's tools are offered to the model under their own names while their definitions fit a tenth of its window. A connector not started yet, or too large, is still loaded on demand.
- A connector's answer is read up to 100,000 characters; it was cut at 4,000.
- When a file tool finds nothing by a name on this computer, its answer names the connectors that may hold it.
- A tool result too long for the model's window is kept whole in a file of the app's own, and the character reads the part it needs from there. Before, the part left out was gone.
- Every tool call of a round runs, ten reads at a time. Calls past the tenth used to be answered without running.

### Recommendations

- Finds now come from many more platforms without signing in: Tencent Video, iQIYI, Youku, Mango TV, CCTV, Pear Video, Douyu, Bilibili Live, Niconico, Rutube, TED, PeerTube, Odysee, CHZZK, SOOP, France.tv, ARD Mediathek and RTVE Play, and, beside the videos, GitHub, Douban, CSDN, Lemmy, Tumblr, Goodreads, WeRead, WEBTOON and MyAnimeList.
- In the first-run tour and in Settings > Recommendations you pick the platforms you use, those of your language and country first. A pick is a preference, not a filter: those platforms are drawn more often, and the sample finds in the tour include one from each where there is one.
- Platforms whose lists need an account, such as Douyin, Kuaishou, Xiaohongshu, Weibo, TikTok, Instagram and X, are read from your own feed once you have signed in to them in the app's browser, after you agreed the first time you picked one: one notice says what is read, the risk to the account and how to stop. A no keeps the pick a preference and asks again at the next pick. Stop it for a site in Settings > Connections or by telling the character, which turns reading off at once but asks before turning it on; a site you turned off, or that stopped at a check, stays off when you pick it, even after you forget the site. A video found there plays on its card.
- Douyin and TikTok links in every form (a video opened over a list, a share page, the mobile site, a picture note) are one video with its caption, author, cover and the site's own player, and a short link is followed to where it goes. Their hot lists (Douyin's “Trending”, TikTok's Explore) are read signed out.
- Your Douyin and TikTok feeds are read from “Featured” and Explore, where each card is a link: each video is kept with its caption, author and cover, and plays on its card. Douyin's search and either site's messages and following feed still need you signed in.
- A find with no picture, or one whose picture cannot be had, gets a text card of its own in the chat, the history list, the pet's card and the first-run tour: the title is larger and the summary has the room a picture would take, and a video with no cover still has its play button.
- The preferences card in Settings is simpler: the platforms and the topics you chose, and what the app has learned about you, which you can reset.
- The sample finds of the first-run tour are chosen to teach the app the most from your answers: each of your topics and platforms, video and text, and a couple outside your topics come up, from different sites and subjects, so ten answers say more about what you like.
- Finds from your signed-in feeds (Douyin, Xiaohongshu, Weibo, TikTok and the rest) now keep their cover, and a card whose picture failed to load once asks again instead of staying blank; more covers are kept from sites that serve large photos, pages of one site are asked for theirs one at a time, and covers named without https are fetched over it.

### Updates

- Settings › About shows the version, checks for a new release on request, and says what to do for the way Mibo runs here. The installed Windows app updates itself from there: it downloads the installer, checks it, closes, installs over the same folder with the options chosen at the first install, and opens again on the same data. The first start after says in the chat which version is now running, or that the update did not finish, with the release page. The first such update is from 0.2.0 to the release after it.
- The installer is taken only from the release the app's own check found, newer than this version, over https from GitHub, no larger than the release lists it; its SHA-256 must match the release's `SHA256SUMS.txt`, and once a release with a signed checksum file is installed, an unsigned one is refused. Setup runs as you, never as administrator, and the file is held unchanged from the check until it starts. Only the button in the app's own window starts an update; the character cannot.
- The Mac app downloads and checks the new disk image and opens it for you to drag over the old copy. A pip install, a checkout and the zip are shown the command or the download that updates them.

### Settings

- The character knows the app's settings: it can list them, open Settings at an item and change one. A change that widens nothing is made at once; keys are never shown.
- The notice that page text, window pictures and file text go to the model service you chose is shown once, when a service is first saved, and again only when the service changes.
- The interface has a new palette: primary actions are ink, as the send button is, and links, switches, focus and "new" tags share one quiet blue that no longer changes with the character. The character's own colour marks only the character: its face, its card in the picker and the line along the window's top.

### Models

- On a model with a small context window, the first request is smaller: tools are sent in order of need while they fit, the rest are loaded on demand, and an installed skill is listed by its description alone, and the list of skills is shorter: past its room for that window, a skill is listed by name. When a model service refuses a request as too long and states its size, the request is fitted again to that size.

### Documentation

- The READMEs, the in-app about line and the package descriptions now present Mibo as a personal agent on your own computer, with the character second.

### Fixes

- Mibo's icon stays in the notification area for as long as the app runs, with the window open or the pet out too. It used to appear only once the window was put away.
- A command's `PATH` starts from Windows' real folder. On a computer where Windows is not in `C:\Windows` it named a folder that does not exist.
- In first-run setup, a model service that is not in the list is reported as an invalid service, not as a general failure.
- In Settings, clicking the label of a key field focuses the field.
- The line a scheduled task writes when it stops at a limit or fails is in the language in use when it is written.
- Stop pressed while a reply is still starting always ends that reply; after a slow start the press used to be lost.
- On a busy computer, the first command after the app starts is no longer treated as unreadable when Windows PowerShell is slow to start.
- The app starts about 0.2 s sooner: the feed parser is loaded when the first feed is read.

### Development

- The largest modules and scripts are split by what they do; the largest source file went from 2,700 lines to under 900. Behaviour changes only where this list says so.
- The lint rule set is written in `pyproject.toml`, and CI runs `ruff check .` over the whole repository.
- The suite runs one process per core: `python -m pytest -q -n auto --dist loadfile`.
- `python -m mibo.taste_replay replay` replaces `python -m mibo.taste replay`.

## [0.1.0] - 2026-11-22

First release. Attached below: an installer and a zip that needs no installing for Windows 10 and 11 (x64), a disk image for macOS on Apple silicon, and the wheel, which is also on PyPI as `mibo` for any system with Python 3.10–3.14. Mibo needs a model service you choose, with your own key, or a model server on your computer.

### Conversation and models

- One character, in a window and, on Windows, as a figure on the desktop. Built-in characters or one you write.
- Any OpenAI-compatible service: 18 are listed in Settings (DeepSeek, Qwen, Kimi, GLM, OpenRouter, OpenAI, Claude, Gemini and others), plus any address you enter. Ollama and LM Studio are found when they run on the computer; OpenRouter's free models need only a sign-in.
- Replies call tools natively, from one catalogue of tools for every model; the steps a reply took are listed under it.
- A context budget from the model's window: a gauge in the model menu, Summarize now and Clear context. A long chat keeps one summary of its older turns, readable in the chat.
- Windows and prices of listed models come from a bundled models.dev catalogue: spending is shown in money, with an optional monthly limit. A backup model answers while the main one fails.
- Temporary chats that leave no record, and search over past chats.

### Memory

- Dated facts and plans about you, shown and edited in Settings › Memory, with a trace in the chat where they are used. A list exported from another assistant can be imported item by item.
- Identity numbers, card numbers, passwords and verification codes are never stored.
- Chats and caches are kept in one SQLite file in the data folder; a forgotten line is removed from the file itself.

### Recommendations

- One find at a time from public sources, ranked by how long you stay rather than by clicks. Each card states its reason, takes feedback with undo and stays in the history list.
- Asked for something in chat, the character picks a find on that subject, or looks it up on the web when none fits.
- A daily pace, quiet hours, and nothing shown during games, full-screen video or presentations.

### The web

- Walks: up to three a day by default, the character reads public pages as a visitor through the Edge, Chrome or Chromium already installed, signed out and honouring robots.txt. Settings › Going out sets the pace or turns them off.
- A page is read at once, as a browser shows it: its own character set, its main text, headings, lists and tables; a long page by outline and section.
- Web search with no key, or with a Brave or Tavily key.

### Built-in browser (Windows)

- Links open in the app beside the chat: tabs, private tabs, find, print, zoom, downloads, history and site permissions. Sign-ins stay in the app's own browser profile.
- The character opens pages, looks at them as a snapshot with numbered controls and acts on them: click, type, choose, press keys, hover, drag, scroll and upload a file you named, in the tab in front or in one out of sight.
- What a press sends is watched and judged; a cookie banner gets its most private choice.

### Other programs (Windows)

- Other programs' windows are read and operated through UI Automation, including windows drawn by Chromium (Electron apps). A control without a name is described by its size, shape, colour and the words beside it.
- Keys and clicks wait until you leave the keyboard and mouse alone. Password managers, security and system settings, installers, terminals, banking and payment programs, and anything run as administrator are never operated.

### Files and commands

- Commands are read before they run: PowerShell on Windows, bash on macOS and Linux.
- A new data folder may read Desktop, Documents, Downloads, Pictures, Music and Videos; other folders are granted from a card or in Settings, and any grant can be taken back.
- File changes in each turn can be undone from under the reply. On Windows, deletions go to the Recycle Bin.

### Skills and connectors

- Skills (`SKILL.md` folders, as the Agent Skills format has them) from a curated market, a folder, a zip, an address or other apps. Each installed skill is listed to the model, which loads one when needed; `/name` at the start of a message starts one.
- MCP servers from a curated market or the MCP Registry. A tool marked read-only whose name is a read runs directly; the rest go through the review and the card; one that pays, deletes or changes an account or access asks every time, whatever its maker marked. Node.js and uv are downloaded into the data folder only when you add a server that needs them.

### Scheduled tasks

- Reminders, tasks and condition checks on a rhythm, made in chat or in Settings › Scheduled tasks.
- A run only reads, plus the kinds of action allowed when the task was made; anything else is offered as a button for you to press.

### Permission and privacy

- One acting mode for pages, programs, files and commands: off, view only, or automatic review (the default), in which what only reads or can be undone goes ahead, a reviewer model judges the rest, and a card asks you when it does not pass.
- Paying or buying, deleting, and changes to an account's security or access ask every time, in every mode, with no "always allow". On banking, payment, health and mail sites every action asks.
- Passwords, payment details and verification codes are never read or typed by the character.
- Settings are kept in `settings.json` in the data folder; keys for the model, search and connectors are kept in the system's credential store (Windows Credential Manager, the macOS keychain, Secret Service on Linux).
- Backups with or without keys, restore, and reset in Settings › This computer.

### Also

- Ten interface languages: English, Simplified Chinese, Traditional Chinese, Japanese, Korean, Spanish, French, German, Portuguese (Brazil) and Russian.
- Mibo starts at sign-in by default; Settings › This computer turns it off.
- It checks for a new release at most once a day, sending only its version number, and says when one is out.

### Known limits

- **Unsigned installers.** Neither installer is code-signed. On Windows, SmartScreen shows "Windows protected your PC": choose More info, then Run anyway. On macOS the app is not notarized: the first open is blocked, and System Settings › Privacy & Security › Open Anyway allows it.
- **Windows-only parts.** The built-in browser and acting on pages, other programs, the desktop figure and Recycle Bin deletions are Windows only. On macOS and Linux, Mibo chats, remembers, recommends, goes out on the web, and works with files, commands, skills, MCP servers and scheduled tasks.
- **Platforms.** The macOS build is for Apple silicon only; Linux has no package of its own and installs from PyPI or runs from source.
- **Updates.** There is no automatic update: install the new release over the old one; the data folder is kept.
- **Replies** appear whole when finished; they are not streamed.
- **Walks** need Edge, Chrome or Chromium installed.
- **Spending** shown from catalogue prices ignores peak-hour and long-context pricing, so it can read low for some services.

[Unreleased]: https://github.com/wangkant/mibo/compare/v0.6.0...HEAD
[0.6.0]: https://github.com/wangkant/mibo/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/wangkant/mibo/compare/v0.4.3...v0.5.0
[0.4.3]: https://github.com/wangkant/mibo/compare/v0.4.2...v0.4.3
[0.4.2]: https://github.com/wangkant/mibo/compare/v0.4.1...v0.4.2
[0.4.1]: https://github.com/wangkant/mibo/compare/v0.4.0...v0.4.1
[0.4.0]: https://github.com/wangkant/mibo/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/wangkant/mibo/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/wangkant/mibo/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/wangkant/mibo/releases/tag/v0.1.0
