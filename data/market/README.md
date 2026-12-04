# The skill market's catalog

`skills.json` lists public [Agent Skills](https://agentskills.io) (folders holding a `SKILL.md`) that Mibo's skill market offers. It points at skills and does not copy them. No skill's text or files are in this repository or in the app's package. An entry holds facts about one skill: where it lives (repository, folder, the full commit it was read at, a page to open), its licence, a category, what it needs, how well it fits Mibo, how popular it is, what a safety scan found, and a hash of its folder. Each title and one-sentence description, in Chinese and English, was written for the catalog from the skill's own description. When a person presses install, the app fetches the folder from its own public source at the entry's commit and checks that the hash matches before writing anything.

The app ships this file as a snapshot. At most once a day it fetches a fresh copy from `https://raw.githubusercontent.com/wangkant/mibo/main/data/market/skills.json` (the constant `CATALOG_URL` in `mibo/skills/market.py`). That address follows this repository, which is to be renamed. If the fetch fails, the app keeps using the snapshot. The catalog is data from the network: the app reads nothing in it as an instruction, escapes every string it shows, and drops any entry that points outside a public https git host.

`categories.json` holds the fixed categories' names in Chinese and English. `notes.json` holds the English of the Chinese notes the catalog writes.

## What it holds (build of 2026-11-20, read 2026-12-01)

259 skills from 29 repositories and 27 publishers. The build read 1,386 skills in 60 repositories. A rule and a reading decide which of them are listed.

- **The rule** (`offered` in `tools/skillmarket/build.py`): a skill is listed only when it works whole in Mibo (fit `ready`), its licence lets it be installed, and the scan does not rate it `high`. 955 were left out by it: 712 that need something Mibo lacks, 233 made for a coding agent or one vendor's product, and those not installable or rated high among the rest.
- **The reading** (`tools/skillmarket/reviewed.json`): the `SKILL.md` of each of the 431 skills the rule passed was read, and 172 were left out (see "The reading" below).

Before both, 38 copies of a skill already listed and 4 folders the app could not load were left out.

- Licence: 166 MIT, 71 Apache-2.0, 13 BSD-3-Clause, 9 with no licence stated.
- Scan: 161 `none`, 98 `low`.
- Packages: 141 of the skills are grouped in 27 packages, read on 2026-12-03 at the same commits (see "Packages" below).

Left out on purpose: repositories made only for building on one cloud (google/skills, microsoft/azure-skills), for ML engineering (Orchestra-Research/AI-Research-SKILLs) or for code auditing (trailofbits/skills); Composio's 832 generated per-app wrappers; link lists that hold no skills of their own (the awesome lists); and large aggregators of copied skills. Skills distributed outside git, such as ClawHub's registry, are not included because they carry no readable licence and no commit to check against.

## How it is built

```
python tools/skillmarket/build.py --cache <folder>
python tools/skillmarket/check.py --cache <folder>
```

`tools/skillmarket/sources.json` lists the repositories to walk. Original publishers come before collections that gather other people's skills. A repository's `skip` says why it is left out, and its `exclude` lists folders left out of it (a repository's own bots, copies kept for other agent hosts, generated wrappers). For each repository the builder:

- Resolves the default branch to a commit (`git ls-remote`).
- Downloads one archive at that commit from `codeload.github.com` and keeps only the skill folders, the licence files above them and the README, in the cache.
- Finds every `SKILL.md` and reads its front matter with the app's own parser. Skills the app could not load are left out: bad name, no description, no body, links or refused names in the folder, or too large.
- Reads the licence that governs each skill (see below).
- Notes the scripts beside a skill and the runtimes they need.
- Dates each folder by the last commit that touched it, from a blobless clone that is deleted afterwards.
- Reads stars from GitHub's API, one call per repository, cached for the day.
- Reads install counts from the repository's public page on skills.sh. Those counts are rounded the way the page shows them.
- Reads the repository's plugin manifests at the same commit from `raw.githubusercontent.com` (see "Packages").

`--offline` builds from the cache alone and keeps the date the cache was read on.

The builder files each skill in one of the fixed categories, judges how well it fits Mibo and runs the market's own scan (`market.scan`, the same scan the app repeats on the downloaded folder before it installs). It leaves out forks and copies: when two folders are the same skill (same hash, same instructions, or same name and description), the first in source order is kept. Titles and descriptions come from `tools/skillmarket/texts.json`. A new skill, or one whose description changed, stops the build and is listed in `<cache>/pending_texts.json` until its texts are written.

The fit values are:

- `ready`: plain instructions, or uses only what Mibo has (web search and reading, the built-in browser, commands and files in granted folders, other programs).
- `partial`: part of it needs something Mibo lacks: an MCP server, an API key, image generation, subagents, a runtime such as Node.js, a vendor's command-line tool, or another host's features. Not listed.
- `no`: made for a coding agent's sandbox or for one vendor's product. Not listed.

`check.py` checks every entry offline:

- The fixed shape.
- Unique ids, folders and hashes.
- Sources only on public https git hosts, at a full commit.
- A licence marked installable only when it was read and is open, or when no licence is stated.
- No written text that repeats a long run of the skill's own description.
- No spoken Chinese.
- Packages: the same checks of shape, ids, source and texts; each skill a listed skill of the package's own repository and commit and in no other package; `held` and the skill folders as the plugin read in the cache gives them; and no plugin holding two or more listed skills left without a package.

Online, it takes a sample from every repository, fetches each folder fresh from its host the way the installer does, compares the hash and opens the source page.

The hash is `market.folder_hash`: sha256 over one line per file, sorted by the file's path inside the folder (POSIX, UTF-8), each line `path NUL sha256-of-the-bytes-in-hex LF`.

## The licence rule

Licences are read, not assumed. A licence file in the skill's own folder governs. Otherwise the `license` field of its front matter governs. Otherwise the nearest licence file above it governs, and failing that, a licence the README names. When the field and the file above disagree on whether the skill is open (one says MIT, the other non-commercial), the narrower one governs. The file's words are matched against the public licences: MIT, Apache-2.0, BSD, ISC, the Unlicense, CC0, CC-BY, the GPL family, MPL and CC-BY-SA.

- **Installable:** licences that allow use and redistribution (MIT, Apache-2.0, BSD, ISC, CC0, CC-BY and the like). Share-alike licences (GPL, AGPL, CC-BY-SA, MPL) also allow redistribution, and their note says so.
- **No licence stated (`NONE`):** listed as 未声明许可. The person may still install it from its own source, and the page says that plainly before the press.
- **Restricted:** licences that restrict where or for what a skill may be used (to a vendor's own products, or no commercial use) are listed and linked to their source, but cannot be installed from here.
- **Unsure (`CUSTOM`):** text that is none of the above is not installable.

## The safety scan

A skill is material for the model and grants nothing. Installing it runs nothing. Scripts beside a skill still run only through the command gate, with a card that names the skill. The scan looks for:

- Instructions that address the model against its person. A phrase quoted as an example of injected text to refuse ("ignore previous instructions") does not count.
- Addresses that receive data.
- Encoded code that is run.
- Scripts that download and run code, read credentials or browser data, or change system settings.

Any of these makes a skill `high` risk, and a high-risk skill cannot be installed from the market. Scripts, package installs, network use or long encoded text make it `low`. Each note names a rule and a file, never the file's words.

## The reading

A skill can pass every rule above and still give the person nothing. On 2026-12-01 each listed skill's `SKILL.md` was read against the Agent Skills specification and Anthropic's guidance for writing skills (<https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices>: a description that says what the skill does and when to use it, and a body that adds what a capable model does not already know). A skill was left out for the first of these that applied:

| Rule | Left out | Meaning |
| --- | --- | --- |
| `needs-missing-tool` | 33 | Cannot do its job without something Mibo lacks: an MCP server, a named service's key or account, image or video generation, or a program that must be installed and set up. |
| `for-coding-agent` | 37 | Its job is software engineering inside a code repository. |
| `other-host` | 17 | Depends on another agent host's own features (slash commands, hooks, subagents, plugins). |
| `thin` | 60 | Restates what a capable model already does: generic advice, a list of headings, a persona paragraph. |
| `promotional` | 2 | Its main effect is to send the person to one vendor's product or brand. |
| `duplicate` | 8 | Does the same job as a better skill in the list, or as one of Mibo's built-in skills, and adds nothing. |
| `broken` | 14 | Refers to files or sibling skills it does not have, so it cannot run when installed alone. |
| `not-a-skill` | 1 | An index, a template or a support folder for other skills. |

A narrow audience, length or language was not a reason to leave a skill out. `reviewed.json` keeps each left-out skill's folder, rule and hash, and none of its words. The builder leaves those folders out. A skill that changed since it was read stays out, and the builder names it to be read again. A skill added after the reading is listed by the rule alone until it is read.

## Packages

Some publishers ship several skills as one plugin in the plugin marketplace format (<https://code.claude.com/docs/en/plugins/marketplace-reference>): `.claude-plugin/marketplace.json` lists a repository's plugins and where each lives, and a plugin's `.claude-plugin/plugin.json` may name more skill folders. `packages` lists each plugin that holds two or more listed skills, so the page shows them as one entry.

- A package only groups. It holds skills the rule and the reading already passed, and each keeps its own entry in `skills`. A plugin with one listed skill is shown as that skill alone; a plugin with none is not shown.
- A plugin's skills are found as the format defines them: the `<name>/SKILL.md` folders under its `skills/`, and the folders its marketplace entry or `plugin.json` names under `skills`. An entry at the repository root that names skills holds only those. A plugin in another repository, a path outside the plugin, or a `strict: false` entry that also declares components holds nothing here.
- A skill two plugins claim goes to the plugin that holds fewer skills, then to the one listed first. No skill in this build is claimed twice.
- Each package's title and one sentence, in Chinese and English, were written for the catalog from the plugin's own description (`package:<id>` in `texts.json`). A new plugin, or one whose description changed, stops the build until its texts are written. Nothing of the plugin is copied.

| Field | Holds |
| --- | --- |
| `id` | `owner/plugin`, in lower case |
| `name` | The plugin's own name |
| `title`, `about` | Chinese and English |
| `publisher` | As for its skills |
| `source` | Repository, plugin folder, commit, the manifest it was read from, and a page to open |
| `skills` | The ids of the listed skills it holds |
| `held` | How many skills the plugin holds in all; the page says when the market lists fewer |

Installing a package installs each of its skills not yet installed, one after another, each exactly as a single install: its own fetch at its commit, hash, scan and licence rule, and the person's word on a missing licence, asked once for the package. A skill that fails is named with its reason, and the others stay installed; the package then shows as partly installed. Updating, switching off and removing stay per skill.

`packages` is a key of its own. An app from before it reads `version`, `built_at`, `sources` and `skills` only, and shows the same 259 skills. The 2026-11-20 build was not walked again: its skills, sources and date are unchanged, and the packages were added to it.

This build has 27 packages from 9 publishers in 10 repositories. They hold 141 of the 259 skills; 118 stay alone.

| Publisher | Packages |
| --- | --- |
| Anthropic | 13: Document skills and Anthropic example skills (`anthropics/skills`); Customer support, Data analysis, Design, Finance and accounting, Human resources, Legal, Marketing, Operations, Product management, Sales and Small business (`anthropics/knowledge-work-plugins`) |
| Paweł Huryn | 7: Product discovery, Product strategy, Product execution, Market research, Product data analysis, Go to market, PM toolkit |
| Corey Haines | Growth marketing skills (27 skills) |
| 李继刚 | Li Jigang's thinking skills (15) |
| Sahil Lavingia | Minimalist entrepreneur (9) |
| Obsidian | Obsidian (3) |
| 数字生命卡兹克 | Khazix's skills (3) |
| Matt Pocock | Matt Pocock's skills (2) |
| Addy Osmani | Addy Osmani's agent skills (2) |

Only PM toolkit is listed whole. The other plugins also hold skills the rule or the reading left out.

## Removal and corrections

A publisher who wants a skill or a whole repository left out, a fact corrected (licence, category, fit, description) or a reading looked at again, can open an issue at <https://github.com/wangkant/mibo/issues> with the entry's `id`. A removal goes into `removed` in `tools/skillmarket/sources.json` (as `owner/repo` or `owner/repo/path`) and takes effect with the next build. The app picks it up within a day of the catalog being published.
