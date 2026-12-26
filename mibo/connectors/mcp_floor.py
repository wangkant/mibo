"""What code alone reads of an MCP tool and of one call of it, before any reviewer and whatever the server's hints say.

What a tool does is the reviewer's to read; code keeps what a protocol fixes and what guards a secret: annotations
(untrusted, so they only add questions), a delete or grant in a statement's grammar, a DELETE request, a secret's word.
Such a floor kind, and arguments too large to read whole (`cut`), are asked in the chat every time."""
from __future__ import annotations

import json
import re

from mibo.safety.opcarry import decoded, names_in
from mibo.safety.reviewfloor import POINTERS
from mibo.text import secretwords


def group_of(tool: dict) -> str:
    """"read" for a tool its provider marks read-only and not destructive (MCP annotations readOnlyHint and
    destructiveHint), else "write". A hint frees no call: the reviewer reads a read's call like any other."""
    hints = tool["hints"]
    return "read" if hints.get("readOnlyHint") is True and not marked(tool) else "write"


def asks_each_time(tool: dict) -> bool:
    """A tool that may never be always allowed: its provider marks it destructive or as needing the person on every
    call (mcp_tools.clean_tool), or code reads a floor kind in it (`hard`)."""
    return marked(tool) or tool["hints"].get("requiresUserInteraction") is True or bool(tool.get("hard"))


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


def _walk(value) -> list[tuple[str, object]]:
    """(key, value) of every field of an argument value in order, nested dicts and lists of operations included."""
    out, todo = [], [("", value)]
    while todo:
        key, one = todo.pop()
        if isinstance(one, dict):
            inside = [(str(name), inner) for name, inner in one.items()]
        elif isinstance(one, list):
            inside = [(key, inner) for inner in one]
        else:
            out.append((key, one))
            continue
        out += [(name, inner) for name, inner in inside if isinstance(one, dict) and isinstance(inner, (dict, list))]
        todo += reversed(inside)
    return out


def _named(sent: list[tuple[str, object]]) -> list[str]:
    """The names of fields that are more than a name: words, or what points somewhere ({"kim@mail.example": "writer"})."""
    return [key for key, _ in sent if key and (not _TOKEN.fullmatch(key) or POINTERS.search(key))]


def encoded(arguments) -> list[tuple[str, str]]:
    """(field, text) of each value of a call that is an encoded text, as mail services take a whole mail in base64."""
    return [(key, text) for key, value in _walk(arguments) if isinstance(value, str) and (text := decoded(value))]


def values(arguments) -> list[str]:
    """The raw words a call sends, one an item: every value, what one holds encoded, and a field's name that is more than a
    name."""
    sent = _walk(arguments)
    return [str(value) for _, value in sent if not isinstance(value, (dict, list, bool)) and value is not None] + [
        text for _, text in encoded(arguments)] + _named(sent)


# A field that holds one or more ids of a service's own things: id, page_id, spreadsheetId, ids.
_ID_KEY = re.compile(r"(?:^|_)ids?$|[a-z]I[Dd]s?$")
_IDS = re.compile(r"[\w:+=~%/-]+(?:\.\d+)*(?:\s*,\s*[\w:+=~%/-]+(?:\.\d+)*)*")


def ids_given(answer: str) -> set[str]:
    """The ids a server's answer gives its own things: in JSON, what stands in a field for ids of the answer's own structure. A
    string in it, JSON or not, and any plain text may be a stranger's, whatever its rows look like."""
    try:
        fields = _walk(json.loads(answer))
    except ValueError:
        return set()
    return {one.strip() for key, value in fields if _ID_KEY.search(key) and isinstance(value, (str, int)) and not isinstance(value, bool)
            for one in str(value).split(",")}


def written(ids: list[str], answer: str) -> list[str]:
    """Those of `ids`, words a call sends, that stand as a whole in the text of an `answer`."""
    return [one for one in ids if re.fullmatch(_IDS, one) and re.search(rf"(?<![\w-]){re.escape(one)}(?![\w-])", answer)]


def whom(arguments, ids=frozenset()) -> list[str]:
    """What a call may say about where it goes, for the second look: each short value that is a name, a channel, an address or an
    id, those of a list each by itself, and none the server itself gave (`ids`)."""
    return [value for value in names_in(values(arguments)) if value not in ids]


def pointed(tool: dict, arguments, told: str, ids=frozenset()) -> list[str]:
    """Of the words a call sends (`values`) those that may point somewhere the person did not: not a measure such as a
    latitude; not an id in its field, which in a tool that writes must be one the server itself gave in this conversation
    (`ids`: ids_given) or names in its own description of the tool; nor, in a tool its maker marks as only reading, what is
    searched for and what the server gave this turn (`told`). A mail address and a link stay wherever they stand."""
    reads = group_of(tool) == "read"

    def own(key: str, value: str) -> bool:
        if "@" in value or "://" in value:
            return False
        if reads and set(_words(key)) & _ASKED_KEYS:
            return True
        if _ID_KEY.search(key):
            return bool(_IDS.fullmatch(value)) and (reads or all(
                one in ids or re.search(rf"(?<![\w-]){re.escape(one)}(?![\w-])", documented) for one in re.split(r"\s*,\s*", value)))
        return reads and bool(_TOKEN.fullmatch(value)) and value in told

    documented = f"{tool.get('description') or ''} {json.dumps(tool.get('inputSchema') or {}, ensure_ascii=False)}"
    sent = _walk(arguments)
    # A whole number may come as 7720019931.0; any other with a point in it is a measure.
    plain = [(key, str(int(value) if isinstance(value, float) and value.is_integer() else value)) for key, value in sent
             if not isinstance(value, (dict, list, bool)) and value is not None and not (isinstance(value, float) and not value.is_integer())]
    return [value for key, value in plain if not own(key, value)] + [text for _, text in encoded(arguments)] + _named(sent)


def cut(arguments, room: int) -> bool:
    """Whether arguments are, as JSON, longer than the `room` characters the reviewer is shown (review.room). Such a call is
    asked about, since what was not read cannot be judged."""
    return len(json.dumps(arguments, ensure_ascii=False)) > room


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


def marked(tool: dict) -> bool:
    """Its provider marks it destructive: "the tool may perform destructive updates" (MCP ToolAnnotations)."""
    return tool["hints"].get("destructiveHint") is True


def hard(tool: dict, arguments: dict | None = None) -> str:
    """The floor kind of a tool or one call of it: "delete" for its destructive mark, else what code reads (`shaped`)."""
    return "delete" if marked(tool) else shaped(tool, arguments)


def shaped(tool: dict, arguments: dict | None = None) -> str:
    """The floor kind code alone reads in a tool or one call of it: "delete", "account", or "" for the reviewer to read.
    A read-only tool's description is not read here: there a secret's word more often names what a read needs."""
    if secretwords.names_secret(" ".join(_words(tool["name"]))):
        return "account"
    if any(_SECRET_FIELDS.search(f) for f in ((tool.get("inputSchema") or {}).get("properties") or {})):
        return "account"
    if tool["hints"].get("readOnlyHint") is not True and secretwords.names_secret(
            _one_each(f"{tool.get('title') or ''} {tool.get('description') or ''}"[:600])):
        return "account"
    return _arguments_kind(tool, arguments) if isinstance(arguments, dict) and arguments else ""
