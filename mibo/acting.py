"""How much the character may do by itself when it acts for the person: one mode for every place it acts in
(pages in the app's browser, other programs' windows, commands and files), chosen by the person (the pane's chat box,
Settings › programs, Settings › files and commands all set the same mode) and read again at every action, so a change
made while a task runs holds from its next step.

    off    it does not act at all; an acting call asks in the chat to turn it on inside the call (turnon.py)
    read   it looks, reads, scrolls and moves between pages; nothing it does sends, saves or changes anything
           (in a program: it only looks; by command: it only reads files in the granted folders)
    auto   automatic review, the default: code first lets through what plainly only reads or moves about, or can
           be undone inside what the person granted (a page's own reads and telemetry, a tab or filter fetching
           what it shows, a read-only command, a file changed in a granted folder under each turn's checkpoint);
           the reviewer (review.py) then judges what is left of the reviewable kinds, and the chat asks the
           person (cardwait.py) only where it does not pass or code says always ask

What no mode loosens, decided here in code: a costly act (`HARD`, cardwait.COSTLY: paying or spending, a deletion
nothing restores, the account itself, access or private details handed over, a binding submission, settings, a
command past the checkpoint) is asked in the chat every time, with no always-allow and no reviewer, and no earlier
yes reaches it (cardwait.reaches); a password, payment detail or code is never typed or read by the character (the
gates); an outward act skips the question only by the person's always-allow for that site, a yes earlier in the turn
or the reviewer's pass, never the reviewer's on a sensitive site (`sensitive`: banks and payment, health, mail and
accounts), where every kind asks, and never after the turn read material when it goes to a place the person did not
name (crossing.held). The reviewer passes nothing while no request of the person's own is under way.

Claude Code's auto mode with its classifier, Claude in Chrome's act-without-asking with its plan, Codex's
approvals reviewer and Qwen Code's approval modes are what this follows.
"""
from __future__ import annotations

import json
import re
import threading
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .cardwait import COSTLY, doing

MODES = ("off", "read", "auto")
DEFAULT = "auto"
FILE = "acting.json"
# The kinds that ask in every mode, each time: the costly ones.
HARD = COSTLY
# Sites where every kind asks and nothing is let through: banks, payment, brokers, health, mail and accounts, by any
# label of the full host (mail.google.com, console.aws.amazon.com), not only the registrable one.
SENSITIVE = re.compile(
    r"(?:^|\.)(?:bank|banking|pay|payment|payments|checkout|billing|wallet|alipay|paypal|stripe|venmo|broker|"
    r"securities|stock|fund|insurance|health|hospital|clinic|medical|pharmacy|mail|webmail|outlook|icloud|account|"
    r"accounts|myaccount|console|login|signin|passport|id|gov|tax|"
    r"icbc|ccb|abchina|boc|bankcomm|cmbchina|psbc|spdb|cib|citicbank|cebbank|cmbc|pingan|webank|mybank|95516|"
    r"unionpay|chase|wellsfargo|citi|hsbc|barclays|schwab|fidelity|vanguard|robinhood|coinbase|binance|okx|gmail|"
    r"proton|bankofamerica|capitalone|americanexpress|usbank|wise|revolut|cash|fastmail|aol|zoho)\.", re.I)
# A registrable host whose name holds this is a bank's (usbank.com, bankofamerica.com).
BANK = "bank"


# The same on a large site's own pages: its account, billing, payment and security pages.
SENSITIVE_PATH = re.compile(r"/(?:account|accounts|myaccount|billing|checkout|payment|payments|pay|wallet|security|"
                            r"signin|login|password|settings?|subscriptions?|admin|tokens?)(?:[/?#._-]|$)", re.I)


def sensitive(where: str) -> bool:
    """A bank's, a payment service's, a broker's, a health service's or a mail service's site or page: `where` is
    an address, a full host or a site, judged by every label of its host, by its registrable name holding BANK, and
    by its path, as the site reads it (percent-encoding undone, case folded)."""
    from .situation import site_of
    where = str(where or "").strip().lower()
    parts = urlsplit(where if "://" in where else "//" + where)
    host, path = parts.hostname or "", parts.path
    for _ in range(3):
        path = unquote(path)
    return bool(host) and bool(SENSITIVE.search(host) or BANK in site_of(host).split(".")[0]
                               or SENSITIVE_PATH.search(path.casefold()))


# Windows whose pictures always ask before they go to a model service: password managers, banks and payment, mail.
SENSITIVE_WINDOW = re.compile(
    r"password|passwort|keepass|bitwarden|1password|lastpass|dashlane|enpass|keeper|authenticator|密码|凭据|"
    r"bank|paypal|alipay|wallet|payment|broker|银行|支付|钱包|证券|网银|"
    r"outlook|thunderbird|foxmail|mailbird|\bmail\b|gmail|e-?mail|inbox|邮件|邮箱|收件箱", re.I)


def sensitive_window(*names: str) -> bool:
    """A window of a password manager, a bank or payment program, or a mail client, by its program's or title's
    words."""
    return any(SENSITIVE_WINDOW.search(str(name or "")) for name in names)


def decide(mode: str, kind: str, site: str = "", area: str = "browser") -> str:
    """What an action of an outside `kind` gets in `mode`: "refuse" (read only), "review" (a kind the reviewer
    may pass, on a site that is not sensitive) or "ask" (a card). A gate's reading of a press (send, like, a
    form) is judged as the one kind "outward" (review.judged)."""
    from .review import REVIEWABLE, judged
    if mode in ("off", "read"):
        return "refuse"
    if kind not in HARD and judged(area, kind) in REVIEWABLE[area] and not sensitive(site):
        return "review"
    return "ask"


class Modes:
    """The person's one mode, in the desktop folder's acting.json: {"mode": "off" | "read" | "auto"}."""

    def __init__(self, desktop: Path):
        self.desktop = Path(desktop)
        self.path = self.desktop / FILE
        self.lock = threading.Lock()

    def mode(self) -> str:
        try:
            kept = json.loads(self.path.read_text(encoding="utf-8")).get("mode")
        except (OSError, ValueError, AttributeError):
            return DEFAULT
        return kept if kept in MODES else DEFAULT

    def set(self, mode: str) -> str:
        from .storage import atomic_write_text
        with self.lock:
            self.desktop.mkdir(parents=True, exist_ok=True)
            atomic_write_text(self.path, json.dumps({"mode": mode}, ensure_ascii=False))
        return mode


def asked(workspace) -> list[dict]:
    """The person's own messages in the conversation whose turn is under way, from the app's chat record, never
    from the model: [{"text", "at", "chat": the conversation, "seq": its number in the chat}, with "answers" on one
    that answered a question], the latest last; none while no turn of theirs is under way."""
    if not workspace._chat_lock.locked():
        return []
    conversation = doing(workspace).get("conversation")
    room = next((chat for chat in [workspace._main, *workspace._chats.values()]
                 if chat.conversation == conversation), None)
    out = []
    for message in room.history if room is not None else []:
        if message.get("role") != "user" or not str(message.get("text") or "").strip():
            continue
        try:
            at = datetime.fromisoformat(str(message.get("at"))).timestamp()
        except ValueError:
            at = time.time()
        out.append({"text": str(message["text"]), "at": at, "chat": conversation, "seq": message["seq"],
                    **({"answers": True} if message.get("answers") else {})})
    return out[-8:]


def kept(workspace) -> list[str]:
    """What the app keeps of the person (personview.private) and the name its settings give them, for code's floor:
    outgoing text that carries any of it past their words asks (review.kept_in). From the character's own store while
    it runs, else from the file."""
    from . import person, personview
    agent = workspace.character.agent
    store = agent.person_store if agent is not None else person.Person(workspace._runtime() / person.FILE)
    return [workspace.config().get("ADMIN_NAME", ""), *personview.private(store)]


def reviewer(workspace):
    """The reviewer's one model call, on the person's own model service as the app's settings name it; in JSON
    mode where the app's check measured the model keeps to it; counted in the page's tally."""
    from . import abilities, drafting
    from .endpoints import chat_completions_url
    from .review import endpoint
    values = workspace.config()
    base, model = values.get("LLM_BASE_URL", ""), values.get("LLM_MODEL", "")
    json_mode = abilities.can(workspace.home / "runtime", chat_completions_url(base), model, "json") == "yes"
    return endpoint(base, values.get("LLM_API_KEY", ""), model, json_mode=json_mode,
                    usage_path=drafting.usage_path(workspace.home, values))
