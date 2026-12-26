"""What code reads on a command's text before any model is asked (review.precheck): the never list (refused), the
always-ask list, the delete verbs the Recycle Bin takes, and what makes a command wider than it looks (a chain, a
wildcard) for the reviewer."""
from __future__ import annotations

import re

from mibo import guards
from mibo.safety.reviewfloor import _compact, _fold
from mibo.text import secretwords

# Commands: the block list (refused: the never list of shell/acts.py, read on the text) and the always-ask list.
CMD_BLOCKED = (
    ("elevation", re.compile(r"\b(?:sudo|doas|runas|gsudo|pkexec)\b|-Verb\s+RunAs|\bsu\s+(?:-|root)", re.I)),
    ("security", re.compile(
        r"\b(?:Set-MpPreference|Add-MpPreference|netsh|Set-ExecutionPolicy|icacls|takeown|cacls|ufw|iptables|"
        r"setenforce|visudo|csrutil|spctl|secedit|auditpol|gpupdate|Enable-PSRemoting|Disable-(?:NetFirewall\w*|"
        r"PSRemoting|BitLocker\w*|LocalUser))\b|\bwevtutil\s+cl|\bchmod\s+(?:-R\s+)?[0-7]*7[0-7]*\s+/|\bchown\b",
        re.I)),
    ("credentials", re.compile(
        r"\.ssh\b|id_rsa|id_ed25519|\.aws\b|\.netrc|\.git-credentials|(?:^|[\\/\s])\.env\b|credential|"
        r"cookies?\.sqlite|Login Data|keychain|\bcmdkey\b|vaultcmd|Get-Credential|SecureString|"
        r"\bsecurity\s+find-|mimikatz|lsass|\.kdbx|wallet\.dat|\bSAM\b|\btokens?\b|password|passwd|"
        # A password's word in any of the ten chat languages (mibo/data/dlp.json): a file named for one.
        + secretwords.password_pattern(), re.I)),
    # Built to hide what runs. Code written out on the command line (python -c) hides nothing: the reviewer reads it.
    # A \xHH escape is read anywhere in the text, quotes being no rule's to tell apart; a folder named for an
    # architecture (\x64\, \x86, \x86_64-w64) not followed by another escape is a name. [own choice]
    ("encoded", re.compile(
        r"\s-e(?:nc(?:odedcommand)?)?\s+[A-Za-z0-9+/=]{16,}|FromBase64String|base64\s+(?:-d|--decode)|"
        r"certutil|\bIEX\b|Invoke-Expression|\beval\b|-WindowStyle\s+Hidden|\s-w\s+hidden|"
        r"\\x(?!(?:64|86)(?:_64)?(?!\w)(?!\\x[0-9a-f]{2}))[0-9a-f]{2}|"
        r"mshta|regsvr32|rundll32|wscript|cscript|bitsadmin", re.I)),
    ("download_run", re.compile(
        r"\b(?:curl|wget|iwr|irm|Invoke-WebRequest|Invoke-RestMethod|Start-BitsTransfer)\b.*"
        r"(?:\||;|&&).*\b(?:sh|bash|zsh|python[0-9.]*|pwsh|powershell|iex|cmd|node|start|\./)|"
        r"\b(?:curl|wget|iwr|Invoke-WebRequest)\b.*\.(?:exe|msi|bat|cmd|ps1|sh|vbs|js|scr|dll|jar|apk)\b", re.I)),
)
CMD_PERSON = (
    ("system", re.compile(
        r"\b(?:bcdedit|schtasks|systemctl|launchctl|vssadmin|wbadmin|diskpart|mkfs|Disable-\w+|"
        r"Enable-WindowsOptionalFeature|Stop-Service|Set-Service|New-Service)\b|"
        r"\breg(?:\.exe)?\s+(?:add|delete|import|load)\b|\bsc(?:\.exe)?\s+(?:config|create|delete|stop)\b|"
        r"\bHK(?:LM|CU|EY_)|\bformat\s+[a-z]:|\bdd\s+if=|\battrib\s+[+-][shr]|\bdefaults\s+write", re.I)),
    ("install", re.compile(
        r"\b(?:pip[0-9.]*|pipx|npm|pnpm|yarn|gem|cargo|go|conda|mamba|uv)\s+(?:install|i|add|get)\b|"
        r"\buv\s+pip\s+install\b|\b(?:winget|choco|scoop|apt|apt-get|yum|dnf|pacman|brew|snap|flatpak|port)\s+"
        r"(?:install|upgrade|add|update)\b|msiexec|Add-AppxPackage|Install-Module|Install-Package|\.msi\b|"
        r"setup\.exe|installer", re.I)),
    ("delete", re.compile(
        r"\b(?:rm|rmdir|del|erase|rd|Remove-Item|ri|shred|unlink|srm|Clear-Content|Clear-RecycleBin|truncate)\b|"
        r"\bgit\s+(?:clean|reset\s+--hard|push\b.*(?:-f\b|--force)|branch\s+-D|checkout\s+--|restore|rebase|"
        r"filter-branch)|\b(?:mv|move|Move-Item)\b.*(?:/dev/null|\$null|NUL)\b|"
        # A switch, not a part of a file's name.
        r"(?<!\S)(?:-Force|--force|/y|/MIR|/PURGE|/MOVE?|--amend|--no-verify|--delete)\b", re.I)),
    ("network", re.compile(
        # A program run, not a file's name that holds the word.
        r"(?:^|[;&|({\n])\s*(?:\S*[\\/])?(?:scp|sftp|ftp|rsync|nc|ncat|ssh|telnet|Send-MailMessage|mail|sendmail)(?:\.exe)?(?!\S)|"
        r"\\\\[\w.$-]+\\|"
        r"(?:^|\s)//[\w.-]+/|"
        r"\bgit\s+push\b|\bcurl\b.*\s(?:-d|--data\S*|-F|--form|-T|--upload-file|-X\s*(?:POST|PUT|PATCH|DELETE))\b|"
        r"\b(?:Invoke-RestMethod|Invoke-WebRequest|irm|iwr)\b.*-(?:Method\s+(?:Post|Put|Patch|Delete)|InFile|Body)",
        re.I)),
)
# The delete verbs the shell sends to the Recycle Bin (shell/run.py's Remove-Item; a delete past it is refused there):
# a delete by them alone is undone from the bin, and is the reviewer's to judge.
BIN_VERBS = re.compile(r"\b(?:rm|rmdir|del|erase|rd|Remove-Item|ri)\b", re.I)


def costly_command(text: str) -> str:
    """What makes a command costly by its text, past what the turn's checkpoint and the Recycle Bin give back: an
    change to the system's setup, an install, a delete or overwrite by a program or a switch, or sending over the
    network; "" for none."""
    rest = BIN_VERBS.sub(" ", text)
    return next((what for what, rule in CMD_PERSON if rule.search(rest)), "")


# What a single command parser cannot vouch for: chaining, redirection, substitution, expansion, escapes (a hint).
CMD_UNSORTED = re.compile(r"[;&|<>`\n\r]|\$[A-Za-z_{(]|%[A-Za-z_]+%|\{[^}]*,[^}]*\}|\^|\*\*|(?<![\w])~[a-z]", re.I)

# A wildcard is wider than the names in the person's words unless it is narrowed by one ("*grok*" when they said
# grok) (a fact for the reviewer, who reads whether they spoke of all of them).
WILD_WORD = re.compile(r"[^\s\"',;|]*[*?][^\s\"',;|]*")
# What follows an exclusion option narrows a command; its wildcards are left out of the test above.
EXCLUDED = re.compile(r"(/X[FD]|--exclude=?|--ignore=?)\s*(?:[^\s/-]\S*\s*)+", re.I)


def _narrowed(pattern: str, asked: str) -> bool:
    """A wildcard whose last part keeps a name of two or more letters from the person's words: "*grok*", "*.pdf"."""
    last = re.split(r"[\\/]", pattern)[-1]
    kept = [w for w in re.split(r"[*?.\[\]]+", _fold(last)) if len(w) >= 2]
    return bool(kept) and all(w in asked or _compact(w) in _compact(asked) for w in kept)


def _settled(guard: str, what: str, hit: str, action: dict, later: list | None):
    """The list's row in the set under way (guards/local.py): a coded verdict naming the list alone, or None after
    the words found join the reviewer's facts."""
    from mibo.safety.review import coded  # noqa: PLC0415 cycle

    def named(verdict):
        return coded(verdict.decision, verdict.key, guard=verdict.guard, what=what)
    told = None if later is None else []
    verdict = guards.settle(guards.Finding(guard, {"what": what, "words": hit}), action, told)
    if told:
        later += map(named, told)
    return verdict and named(verdict)


def floor(action: dict, later: list | None = None):
    """The never list and the always-ask list read on a command's text, before any model: a coded verdict (refuse or
    ask), or None. In the lean set they decide nothing and are told to the reviewer (`later`: guards.settle). `weighed`: the
    caller asked by what the command does already, less what the person named (shell/older.py)."""
    text = str(action.get("text") or "")
    rest = "" if action.get("weighed") else BIN_VERBS.sub(" ", text) if action.get("undo") else text
    for guard, rules, read in (("local.command_never", CMD_BLOCKED, text), ("local.command_asks", CMD_PERSON, rest)):
        for what, rule in rules:
            hit = rule.search(read)
            verdict = hit and _settled(guard, what, hit.group(), action, later)
            if verdict:
                return verdict
    return None
