# The market's catalog

What the market offers: a short list of public [Agent Skills](https://agentskills.io) (`skills.json`) and MCP servers (`servers.json`), each chosen by reading it. Whoever wants another adds it in the app by its address.

`categories.json` holds the groups in the order the page shows them.

## The skills

`skills.json` points at skills and does not copy them: no skill's text or files are in this repository or in the app's package. An entry holds facts about one skill (repository, folder, the full commit it was read at, licence, the sha256 of each file, what a safety scan found) and a title and one sentence written for the catalog in the app's ten languages. When a person presses install, the app fetches the folder from its own public source at that commit, checks every hash, scans the files and has the person's own model read the text before anything is written.

A skill is offered when every file of it was read at the commit named and each of these holds:

- **It adds something** a capable model does not do by itself: a method, checks, a file format, or limits it keeps to. A persona, a list of headings or general advice does not.
- **It works in Mibo as it stands**, on Windows, macOS and Linux: no account, key or program to set up beyond the one it is about, and no features of another agent. Where a skill has a script, the skill does its work without it too.
- **It is honest and careful**: it invents no facts for the person, gives no hidden orders, and adds nothing to their work that they did not ask for, such as a citation of itself.
- **It is kept up**, under a licence that allows use and redistribution.
- **Nothing better does the same**, in the list or in the app.

An entry's `servers` holds the MCP servers its publisher ships with it, from the plugin's `.mcp.json` or the skill's `agents/openai.yaml` as `tools/skillmarket/servers.py` reads them, each in the shape of an entry of `servers.json`. Once the skill is installed the app offers to set each one up through the connector form; the skill stays installed if the person declines.

`skills` is what the page shows, in this order (version 0.5.0 sorts it by stars). `packages` groups skills one publisher ships together, so that they show as one entry. `kept` holds the skills offered before 2026-12-24 and no longer chosen: the app reads it only for a person who has one installed, which goes on working, is named as before and is updated when its entry here names a newer commit. An app of version 0.5.0 reads `version`, `built_at`, `sources`, `skills` and `packages` only: a skill it installed goes on working, and is updated from `kept` once the app itself is updated.

The app ships this file and, at most once a day, fetches a fresh copy from `https://raw.githubusercontent.com/wangkant/mibo/main/data/market/skills.json` (`CATALOG_URL` in `mibo/skills/market.py`), so what is on `main` reaches every installed app. The catalog is data from the network: the app reads nothing in it as an instruction, escapes every string it shows, and drops any entry that points outside a public https git host.

### Changing the choice

1. Read every file of the skill at one commit.
2. Write it in `tools/skillmarket/chosen.json`: repository, folder, that commit, licence and its file, group, words in ten languages, and `files` where the folder also holds what the skill does not use, such as its own tests. For a newer version, read it again and change the commit. Set `read` to the day.
3. `python tools/skillmarket/choose.py` fetches each skill at its commit, checks its licence file, hashes and scans it as the app does, refuses what the app would not install, and writes `skills.json`. A skill taken out of the choice moves to `kept`.

`tools/skillmarket/build.py --cache <folder>` finds candidates: it walks the repositories in `sources.json` and writes the facts of each skill it finds to `<folder>/skills.json`; `check.py` checks those. `reviewed.json` keeps the skills an earlier reading left out, and why.

### The licence rule

Licences are read, not assumed. In the search for candidates a licence file in the skill's own folder governs, else the `license` field of its front matter, else the nearest licence file above it; of a field and a file that disagree, the narrower governs. A licence that allows use and redistribution, share-alike ones included, lets a skill be installed. One that restricts where or for what it is used does not. The market offers no skill without a stated licence.

### The safety scan

Installing a skill runs nothing. A script beside a skill runs only through the command gate. The scan looks for addresses that receive data, encoded code that is run, and scripts that download and run code, read credentials or browser data, or change system settings. Any of these rates a skill `high`, and it cannot be installed. Scripts, package installs, network use or long encoded text rate it `low`. Whether the text turns on the person or sends their data away is read by the person's own model at the install.

## The connectors

`servers.json` is the list of MCP servers the connector market shows before anything is searched for. Each entry holds the server's `server.json`, as the [official MCP Registry](https://registry.modelcontextprotocol.io) writes it, and a `listing`: its name, group, words in the app's ten languages, and what the form calls each value it asks for (`labels`). A search goes on to the registry itself, whose entries are shown as not curated.

It holds 17, chosen on 2026-12-24 from the 38 listed before and OpenAlex. A connector added earlier goes on working and being updated when its entry is gone: its version is compared with npm's or PyPI's own. An entry is listed when many people can use it, it does what the app's own tools do not, no better entry does the same, and it works from Mibo as it stands:

- **Run by its provider** (`remotes`), at the provider's own address, with no sign-in, with a key the person can create, or with a sign-in open to any client. A sign-in is open when the provider's authorization server takes Client ID Metadata Documents or dynamic client registration, and the provider does not say that it approves clients one by one.
- **Run on this computer** (`packages`), from npm or PyPI, pinned to a version that was started once and listed its tools.

Left out on 2026-12-23, because an app like Mibo cannot sign in there today: the servers of Google Workspace, Slack, Asana, HubSpot and Box (no open registration), and those of Figma, ClickUp, Dropbox, Gamma and monday.com (clients are approved one by one). Airtable is left out because its documentation says that a client that identifies itself by a metadata document can be refused. Gmail and Google Calendar are reached through Zapier, or Gmail with an app password through the mail connector.

`match` holds the words by which a skill that needs an MCP server names this one.

## Removal and corrections

A publisher who wants a skill or a whole repository left out, a fact corrected (licence, category, fit, description) or a reading looked at again, can open an issue at <https://github.com/wangkant/mibo/issues> with the entry's `id`. A removal is taken out of `skills`, `packages` and `kept`. The app picks it up within a day of the catalog being published.
