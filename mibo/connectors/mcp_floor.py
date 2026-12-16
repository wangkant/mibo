"""What code alone reads of an MCP tool and of one call of it, before any reviewer and whatever the server's hints say.

No list of words says what a tool does: its name, its description and its arguments are read by the reviewer on
every call that is not asked outright (mcp_hub._permit), as a page's press is (web/gate.py), and a cost it reads
(safety/review.py `costly`) is asked every time. Code keeps what a protocol fixes and what guards a secret:
- the server's annotations (MCP `ToolAnnotations`): one marked destructive is a delete and one marked as needing
  the person asks on every call (`hard`, `asks_each_time`); one marked read-only is a read for the person's settings
  (`group_of`) and is reviewed like any other, since the specification says to treat the hints as untrusted; its
  call is made again after a dropped connection only when it carries no free text (`free_text`, mcp_hub._run);
- a statement or a command by its language's own grammar (`hard`): SQL that deletes, drops, truncates or grants, a
  shell's or a language's own delete, a request whose method is DELETE (RFC 9110);
- a secret's word in the tool's name, parameters or description, by the one secrets dictionary (mibo/data/dlp.json).
Such a call is asked in the chat every time, where a yes to another kind of step earlier in the turn does not reach
it (cardwait.reaches). Arguments larger than code or the reviewer reads whole are asked about too (`cut`). A tool
that runs what it is handed, statements, commands or requests, is `free_form`: no harmless call of it speaks for the
next.
"""
from __future__ import annotations

import json
import re

from mibo.text import secretwords

#: Characters of a call's arguments, as JSON, that the reviewer is shown whole (mcp_hub._review): review.messages
#: keeps 4000 characters of an act's text. A longer call is asked about with no reviewer (`cut`).
ARGUMENTS_CHARS = 4000


def group_of(tool: dict) -> str:
    """"read" for a tool its provider marks read-only and not destructive (MCP annotations readOnlyHint and
    destructiveHint), else "write". A hint frees no call: the reviewer reads a read's call like any other."""
    hints = tool["hints"]
    return "read" if hints.get("readOnlyHint") is True and hints.get("destructiveHint") is not True else "write"


def asks_each_time(tool: dict) -> bool:
    """A tool that may never be always allowed: its provider marks it destructive or as needing the person on every
    call (mcp_tools.clean_tool), or code reads a floor kind in it (`hard`)."""
    hints = tool["hints"]
    return hints.get("destructiveHint") is True or hints.get("requiresUserInteraction") is True \
        or bool(tool.get("hard"))


# A parameter that takes a secret, by the names programs give such a field (the secrets dictionary's English forms
# as identifiers write them).
_SECRET_FIELDS = re.compile(r"password|passwd|passcode|(?:^|_)(?:pin|otp|secret)(?:$|_)", re.I)
# Fields that hold a statement or a command; a tool that says it runs them has every argument read so.
# [own choice] These are the names of the slot a statement goes in, read to know where a grammar applies, never to
# say what a call does.
_CODE_KEYS = frozenset(["sql", "statement", "command", "cmd", "script", "code", "shell"])
# Fields that hold a statement in a database's tool and plain words in a search: there only a whole statement
# counts, at the start or after a semicolon, never the words inside a question.
_ASKED_KEYS = frozenset(["query", "expression"])
_NAMED = r"[\w.\"`\[\]]+"
# SQL's own statements (ISO/IEC 9075: DELETE FROM, DROP, TRUNCATE; GRANT and REVOKE ... ON).
_SQL_STATEMENT = re.compile(
    r"(?:^|;)\s*(?:delete\s+from\s+" + _NAMED + r"|drop\s+(?:table|database|schema|index|collection|view)\s+"
    r"(?:if\s+exists\s+)?" + _NAMED + r"|truncate\s+(?:table\s+)?" + _NAMED + r")\s*(?:;|$|where\b|cascade\b|"
    r"restrict\b)", re.I)
# [own choice] The names of languages and shells a tool is called after or says it runs: which grammar its
# arguments are read by.
_RUNS_NAME = frozenset(["sql", "shell", "bash", "powershell", "terminal", "command", "cmd", "script", "python", "javascript", "code", "exec", "execute", "eval", "run"])
_RUNS_SAID = re.compile(r"\b(?:sql|cypher|shell commands?|statements?)\b", re.I)
_SQL_DELETES = re.compile(r"\bdelete\s+from\b|\bdrop\s+(?:table|database|schema|index|collection|view)\b|"
                          r"\btruncate\s+(?:table\s+)?\w", re.I)
_SQL_SECURITY = re.compile(r"\bupdate\s+\S+\s+set\b[^;]*\b(?:password|passwd)\b|"
                           r"\b(?:grant|revoke)\s+(?:all|select|insert|update|delete|usage|execute)\b[^;]*\bon\b", re.I)
# The delete commands and calls of the shells and languages a command field is written in.
_CODE_DELETES = re.compile(
    r"(?:^|[\s;&|(])(?:rm|del|erase|rmdir|rd|Remove-Item|ri|shred|unlink)\s+\S|\bformat\s+[a-z]:|\bgit\s+clean\b|"
    r"\bfind\b[^;|&\n]*\s-delete\b|\brmtree\s*\(|\bos\.(?:remove|unlink|rmdir|removedirs)\s*\(|\.unlink\s*\(|"
    r"\bfs\.(?:rm|rmdir|unlink)(?:Sync)?\s*\(|\brimraf\b|\b(?:File|Directory)\.Delete\s*\(", re.I)
# [own choice] Fields that name what a call does or hold a request whole: such a tool runs what it is handed
# (`free_form`). What the field says is the reviewer's to read.
_ACTION_KEYS = frozenset(["action", "operation", "op", "method", "intent", "verb", "httpmethod"])
_REQUEST_KEYS = frozenset(["url", "uri", "endpoint", "body"])
# [own choice] The field a request's method goes in, as fetch and the HTTP libraries name it.
_METHOD_KEYS = frozenset(["method", "httpmethod", "httpverb"])


def _one(word: str) -> str:
    """A word without its plural or third-person s: payouts, Deletes, Places, searches."""
    low = word.lower()
    if len(low) > 4 and (low.endswith(("ches", "shes")) or (low.endswith("es") and low[-3] in "sxz")):
        return word[:-2]
    return word[:-1] if len(low) > 3 and low.endswith("s") and not low.endswith(("ss", "us", "is")) else word


def _one_each(text: str) -> str:
    """Prose with each word's plural or third-person s dropped, as names are read."""
    return re.sub(r"[A-Za-z]+", lambda m: _one(m.group()), text)


def _words(name: str) -> list[str]:
    """A tool name's words, lowercased: sendMoney, send_money, send-money, payouts.send and ns/sendMoney all give
    send, money; addSSHKey gives add, ssh, key."""
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", str(name or ""))
    return [_one(w).lower() for w in re.findall(r"[A-Za-z]+|\d+[A-Za-z]*", spaced)]


def _walk(value, key: str = "", depth: int = 0, out: list | None = None) -> list[tuple[str, object]]:
    """(key, value) of every field of an argument value, nested dicts and lists of operations included, to a bound."""
    out = [] if out is None else out
    if len(out) >= 4096 or depth > 6:
        return out
    if isinstance(value, dict):
        for inner_key, inner in list(value.items())[:64]:
            out.append((str(inner_key), inner))
            _walk(inner, str(inner_key), depth + 1, out)
    elif isinstance(value, list):
        for inner in value[:32]:
            if not isinstance(inner, (dict, list)):
                out.append((key, inner))
            _walk(inner, key, depth + 1, out)
    return out


def cut(arguments) -> bool:
    """Whether arguments are larger than what is read whole: past the floor's bounds (_walk's) or, as JSON, past what
    the reviewer is shown (ARGUMENTS_CHARS). Such a call is asked about, since what was not read cannot be judged."""
    return len(json.dumps(arguments, ensure_ascii=False)) > ARGUMENTS_CHARS or _nested(arguments)


def _nested(value, depth: int = 0) -> bool:
    if depth > 6:
        return True
    if isinstance(value, dict):
        return len(value) > 64 or any(_nested(inner, depth + 1) for inner in value.values())
    if isinstance(value, list):
        return sum(isinstance(inner, (dict, list)) for inner in value) > 32 or any(
            _nested(inner, depth + 1) for inner in value)
    return False


# [own choice] One token of the marks an id, a cursor, an enum, a date, a path or an address is written in.
_TOKEN = re.compile(r"[A-Za-z0-9_.:/\\@#+=~%&?-]*")


def free_text(arguments) -> bool:
    """Whether a call carries free text: a field name or a string value that is more than one such token (words, a
    sentence, a quote, a document)."""
    return any(not _TOKEN.fullmatch(key) or (isinstance(value, str) and not _TOKEN.fullmatch(value))
               for key, value in _walk(arguments))


def _runs(tool: dict) -> bool:
    """Its name or its description says it runs statements or commands."""
    return bool(set(_words(tool["name"])) & _RUNS_NAME) or bool(_RUNS_SAID.search(tool.get("description") or ""))


def _declared(schema, depth: int = 0) -> list[str] | None:
    """Every parameter name a schema declares, at any depth; None past 16 levels, as not read."""
    if not isinstance(schema, (dict, list)):
        return []
    if depth > 16:
        return None
    props = schema.get("properties") if isinstance(schema, dict) else None
    names = [str(k) for k in props] if isinstance(props, dict) else []
    for inner in schema.values() if isinstance(schema, dict) else schema:
        more = _declared(inner, depth + 1)
        if more is None:
            return None
        names += more
    return names


def _hands_over(key: str) -> bool:
    """A field holding a statement, a command, a query, an action or a request."""
    return bool(set(_words(key)) & (_CODE_KEYS | _ASKED_KEYS | _REQUEST_KEYS)) \
        or re.sub(r"[^a-z0-9]", "", key.lower()) in _ACTION_KEYS


def free_form(tool: dict, arguments: dict | None = None) -> bool:
    """A tool that runs what it is handed: by its name or description, or by a parameter or an argument holding a
    statement, a command, a query, an action or a request. `hard` reads its calls only by the shapes it knows, so
    one harmless call says nothing of the next."""
    names = _declared(tool.get("inputSchema"))
    return names is None or _runs(tool) or any(
        _hands_over(key) for key in [*names, *(k for k, _ in _walk(arguments or {}))])


def _statement_kind(key: str, value: str, runs: bool) -> str:
    """The floor kind of a statement or a command in one field: one that changes security or access, or one that
    deletes. In a field of plain words (a search's query) only a whole statement counts."""
    if runs or set(_words(key)) & _CODE_KEYS:
        deletes = _SQL_DELETES.search(value) or _CODE_DELETES.search(value)
    elif set(_words(key)) & _ASKED_KEYS:
        deletes = _SQL_STATEMENT.search(value)
    else:
        return ""
    if _SQL_SECURITY.search(value):
        return "account"
    return "delete" if deletes else ""


def _arguments_kind(tool: dict, arguments: dict) -> str:
    """The floor kind what a call sends says by a grammar code knows: a statement or a command that deletes or
    changes access, a request whose method is DELETE (RFC 9110 section 9.3.5), or a value under a secret's field."""
    runs = _runs(tool)
    for key, value in _walk(arguments):
        if not isinstance(value, str):
            continue
        kind = _statement_kind(key, value, runs)
        if kind:
            return kind
        slot = re.sub(r"[^a-z0-9]", "", key.lower())
        if slot in _METHOD_KEYS and value.strip().upper() == "DELETE":
            return "delete"
        if _SECRET_FIELDS.search(key) and value:
            return "account"
    return ""


def hard(tool: dict, arguments: dict | None = None) -> str:
    """The floor kind code alone reads in a tool (and in one call of it, given its `arguments`): "delete" for one
    its server marks destructive, "account" for one named or described with a secret's word or taking a secret,
    "delete" or "account" for a statement, a command or a request that says so in its own grammar; "" for anything
    else, which is the reviewer's to read. A floor kind is
    costly (cardwait.COSTLY): asked in the chat every time, as its own risk. A tool its server marks read-only is
    still read here by its name, its parameters and its arguments; its description is left to the reviewer, where
    a secret's word more often says what a read needs than what the tool changes [own choice]."""
    if tool["hints"].get("destructiveHint") is True:
        # The annotation's own meaning: "the tool may perform destructive updates" (MCP ToolAnnotations).
        return "delete"
    if secretwords.names_secret(" ".join(_words(tool["name"]))):
        return "account"
    if any(_SECRET_FIELDS.search(f) for f in ((tool.get("inputSchema") or {}).get("properties") or {})):
        return "account"
    if tool["hints"].get("readOnlyHint") is not True and secretwords.names_secret(
            _one_each(f"{tool.get('title') or ''} {tool.get('description') or ''}"[:600])):
        return "account"
    return _arguments_kind(tool, arguments) if isinstance(arguments, dict) and arguments else ""
