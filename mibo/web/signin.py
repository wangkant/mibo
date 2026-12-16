"""Signing in to sites: one way for every site, in the app's own browser.

A site asks for an account when its page says so (a password field shown, a
sign-in page, a check), told from the page alone by CHECK_JS, never from a list
of sites. A sign-in box laid over a page whose content is still there is a
prompt, not a wall: the character closes it or reads past it and carries on
signed out. Then the page is the person's: the run, a read or the Connections
page brings it to the pane, the column beside it says in one sentence what is
needed, and the character waits. The person types, scans the code or passes
the check; once the wall is gone the task goes on where it stopped. If the
browser itself filled a saved password, the character may press the site's own
sign-in button, when the person allowed that for the site; it never reads the
field. A one-time code, a CAPTCHA or a new-device check is always the person's.

Signed in or not is told from the session itself, never from a wall seen once:
a site counts as signed in only on evidence of an account (the person finished
the site's sign-in in the pane and the site's session cookies changed, or the
site's own account cookies are there: cookie names, by presence only), and
it stops counting when those cookies are gone or the site sends a page of it
to its sign-in. SITES (signin_sites.json) holds hints about the big platforms
and webmail: where they sign in, which cookie names only an account has, and
where an account's messages are (web/inbox.py reads them; `connected` lists the
sites signed in). A hint that proves wrong is dropped for that site on this
computer.

Cookies and saved passwords stay in the pane's WebView2 profile: nothing here
reads a value out. What is kept per site, in FILE under the desktop folder:
whether it is signed in, since when and on what evidence, the names of the
cookies its session showed, when it was last used, whether the browser filled
a saved password there, the person's choices (read while they are on it, read
on the character's own request during a task) and their answer on “Sign in automatically”. The
background choice is the site card's feed (web/sites.py). A site with no choice
of its own follows the general switch for it (GENERAL_FILE), except that
background browsing and automatic sign-in reach only the content platforms the
app knows (platforms.py), never a mailbox or a sensitive site among them; any
other site takes neither from a general switch (`guarded`).
"""
from __future__ import annotations

import asyncio
import functools
import json
import re
import threading
import time
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

from mibo.store import situation
from mibo.store.storage import atomic_write_text
from mibo.text.langs import content

FILE = "signins.json"
# Walls the character waits behind for the person; the rest end a run as before.
WAITED = ("sign_in", "sign_in_overlay", "verification")
# How long a run waits for the person to sign in, and how long one look of the page may hold the call [own choice].
WAIT_S = 600.0
POLL_S = 12.0
# A sign-in form seen this long ago, gone since with the site's session cookies changed, is a sign-in done [own choice].
SIGNED_WITHIN_S = 1800.0
# Hints about the big platforms' sign-ins (data), and their marks for Settings' picker.
SITES = Path(__file__).with_name("signin_sites.json")
MARKS = Path(__file__).with_name("marks")
AUTO = ("always", "never")
# The general switches, as a home with none set has them: read the page while they browse it, open and read the
# site during a task, browse its own feed in the background, press its sign-in button once the browser filled a
# saved password.
GENERAL_FILE = "signin_general.json"
GENERAL = {"here": True, "task": True, "background": False, "auto": False}

# What the page asks for, read off its structure (the same signals as reader.js, which names their sources; what
# the page says in words is the page judge's, web/pagejudge.py): a check, a sign-in, a sign-in layer in front of a
# page with nothing else on it, or nothing; a sign-in box over a page whose content is still there is a `prompt`
# instead. `form`: a way to sign in shows (a password or code field, a QR code), in the page or in such a box.
# `account`: "out" when the top of the page offers to sign in (the site's hint points at its button, or a link
# there goes to a sign-in page), "in" when it shows an account's avatar or menu by its markup, else "". Whether a
# password field shows and the browser filled it (its :autofill state, never its value), and where the one submit
# button of that sign-in form is. `hint` ({in, out}: selectors) comes from SITES.
CHECK_JS = r"""(hint = {}) => {
  const shown = (e) => { const b = e.getBoundingClientRect(); if (b.width < 2 || b.height < 2) return false;
    const s = getComputedStyle(e); return s.visibility !== 'hidden' && s.display !== 'none' && Number(s.opacity) > 0.05; };
  const textOf = (e) => ((e && e.innerText) || '').replace(/\s+/g, ' ').trim();
  const body = textOf(document.body).slice(0, 20000);
  // A check a person can see: a provider's frame, or the box its widget is documented to sit in.
  const frames = [...document.querySelectorAll('iframe')].filter((f) => shown(f) && f.offsetWidth >= 100 &&
    /captcha|challenge|turnstile|geetest|arkoselabs|hcaptcha|recaptcha\/api2\/anchor/i.test(f.src || ''));
  const widget = [...document.querySelectorAll('.g-recaptcha,.h-captcha,.cf-turnstile,[data-sitekey]')].some((e) =>
    !/^(BUTTON|INPUT)$/.test(e.tagName) && e.getAttribute('data-size') !== 'invisible' && shown(e) &&
    e.offsetWidth >= 100 && e.offsetHeight >= 60);
  const filledOf = (p) => { for (const s of [':autofill', ':-webkit-autofill']) { try { if (p.matches(s)) return true; } catch (e) {} } return false; };
  // A sign-in control: a password or phone field, a field whose autofill token is a sign-in's, or a QR code to scan
  // (a box whose class names one, or a square canvas or named image).
  const SIGN = 'input[type=password],input[type=tel],' + ['username', 'current-password', 'new-password', 'one-time-code', 'tel', 'webauthn']
    .map((token) => `input[autocomplete~="${token}" i]`).join(',');
  const QR = 'canvas,img[src*="qr" i]:not([src^="data:" i]),img[alt*="qr" i],[class*="qrcode" i]';
  const scanned = (e) => { const b = e.getBoundingClientRect();
    return shown(e) && (!/^(CANVAS|IMG)$/.test(e.tagName) || (b.width >= 80 && Math.abs(b.width - b.height) <= 0.1 * b.width)); };
  const signs = (e) => [...e.querySelectorAll(SIGN)].some(shown) || [...e.querySelectorAll(QR)].some(scanned);
  // A sign-in box in front of the page: what sits at the middle of the screen belongs to a fixed layer that holds
  // a sign-in control.
  let layer = null;
  for (const [x, y] of [[0.5, 0.5], [0.5, 0.35], [0.5, 0.65]]) {
    for (let el = document.elementFromPoint(innerWidth * x, innerHeight * y); el && el !== document.body; el = el.parentElement) {
      if (getComputedStyle(el).position !== 'fixed') continue;
      const b = el.getBoundingClientRect(), t = textOf(el).slice(0, 2000);
      if (b.width * b.height >= innerWidth * innerHeight * 0.08 && t.length < 1500 && !el.querySelector('video') && signs(el)) { layer = el; break; }
    }
    if (layer) break;
  }
  // The page's own words outside that box: plenty of them, and the box is only a prompt over a page a visitor may read.
  const outside = layer ? body.length - textOf(layer).length : body.length;
  const prompt = layer && outside > 1500 ? textOf(layer).slice(0, 80) : '';
  const inLayer = (e) => Boolean(prompt) && layer.contains(e);
  // A password field is a sign-in when the page is short, when it is the box's, or when its form is shaped as a
  // sign-in form: one password field to see, not a new password's, beside a field named username
  // (https://www.chromium.org/developers/design-documents/form-styles-that-chromium-understands/). A settings
  // page's "current password" is not one.
  const onePassword = (p) => Boolean(p.form) && [...p.form.querySelectorAll('input[type=password]')].filter(shown).length === 1 &&
    !/\bnew-password\b/i.test(p.getAttribute('autocomplete') || '');
  const signForm = (p) => onePassword(p) && [...p.form.querySelectorAll('input[autocomplete~="username" i]')].some(shown);
  const asks = (p) => body.length < 4000 || inLayer(p) || signForm(p);
  const pwsAll = [...document.querySelectorAll('input[type=password]')].filter((p) => shown(p) && asks(p));
  const pws = pwsAll.filter((p) => !inLayer(p));
  // A one-time code asked for on its own page: still the sign-in, and always the person's. Told by markup: the
  // autofill token, an OTP word among the words of the field's name or id (identifiers, not prose), or a numeric
  // box of 4 to 8 characters the page names nothing else [own choice: the common shape of a code box]. An
  // identifier's words split at camelCase, at digits after letters and at any other mark [own choice], so
  // otp_code, otpCode, TOTPCode and user-2fa name one and footprint or hotpot do not.
  const idWords = (s) => s.replace(/([A-Z]+)([A-Z][a-z])/g, '$1 $2').replace(/([a-z])([A-Z])/g, '$1 $2')
    .replace(/([a-z])(\d)/gi, '$1 $2').toLowerCase().split(/[^a-z0-9]+/);
  const codeOf = (i) => shown(i) && (body.length < 4000 || inLayer(i)) && (i.autocomplete === 'one-time-code' ||
    idWords(i.name + ' ' + i.id).some((w) => w === 'otp' || w === 'totp' || w === '2fa') ||
    (i.inputMode === 'numeric' && i.maxLength >= 4 && i.maxLength <= 8 && (!i.autocomplete || i.autocomplete === 'off')));
  const codesAll = [...document.querySelectorAll('input')].filter(codeOf);
  const codes = codesAll.filter((i) => !inLayer(i));
  let kind = '', evidence = '';
  if (frames.length || widget) { kind = 'verification'; evidence = frames.length ? frames[0].src.slice(0, 80) : 'check widget'; }
  else if (pws.length) { kind = 'sign_in'; evidence = 'password field'; }
  else if (layer && !prompt) { kind = 'sign_in_overlay'; evidence = textOf(layer).slice(0, 80); }
  else if (codes.length) { kind = 'sign_in'; evidence = 'code field'; }
  // A sign-in flow's own short page with no field to see (a QR code to scan, a phone button): its address says so.
  else if (body.length < 4000 && (/^(login|signin|passport|sso|auth|accounts?|id|idp)\./i.test(location.hostname)
    || /\/(log-?in|sign-?in|sso|passport)(\/|$|\.)/i.test(location.pathname))) { kind = 'sign_in'; evidence = 'sign-in page'; }
  const form = Boolean(kind === 'sign_in' || kind === 'sign_in_overlay' || pwsAll.length || codesAll.length || layer);
  // The top of the page: what the site's hint points at; a link there to a sign-in page, by its path alone [own
  // choice: an account's own pages sit on hosts named like a sign-in's, so a host is no evidence here]; or an
  // account's avatar or menu by its class, id or address.
  const band = Math.max(140, innerHeight * 0.15);
  const top = (e) => { const b = e.getBoundingClientRect(); return b.top < band && b.bottom > 0 && shown(e) && !(layer && layer.contains(e)); };
  const pick = (list) => { for (const s of list || []) { try { const e = document.querySelector(s); if (e && shown(e)) return true; } catch (e) {} } return false; };
  const AVATAR = /avatar|user-?(info|menu|face|pic)|account-?(menu|avatar)|profile-?(pic|photo|menu|avatar)|nav-?user/i;
  const avatar = pick(hint.in) || [...document.querySelectorAll('img,[class*="avatar" i],[class*="user" i],[class*="account" i],[class*="profile" i]')].some(
    (e) => top(e) && AVATAR.test([e.className && e.className.baseVal !== undefined ? e.className.baseVal : e.className, e.id, e.tagName === 'IMG' ? e.src : ''].join(' ')));
  const offered = pick(hint.out) || [...document.querySelectorAll('a[href]')].some((a) => /^https?:/.test(a.href) &&
    /\/(log-?in|sign-?in)(\/|$|\.)/i.test(new URL(a.href).pathname) && top(a));
  const account = offered ? 'out' : avatar ? 'in' : '';
  const filled = pwsAll.find(filledOf);
  let button = null;
  if (filled && onePassword(filled)) {
    // The button the filled password goes with: the one submit button of a form that asks for that one password,
    // the button Enter in the field presses (HTML's implicit submission,
    // https://html.spec.whatwg.org/multipage/form-control-infrastructure.html#implicit-submission). Which of
    // several submit buttons signs in is said in their words: such a form is left to the person.
    const submits = [...filled.form.querySelectorAll('button,input[type=submit],input[type=image]')].filter(
      (b) => (b.tagName !== 'BUTTON' || b.type === 'submit') && !b.disabled && shown(b));
    if (submits.length === 1) { const choose = submits[0]; choose.scrollIntoView({block: 'center'}); const r = choose.getBoundingClientRect();
      button = {x: r.x + r.width / 2, y: r.y + r.height / 2, words: (textOf(choose) || choose.value || '').slice(0, 30)}; }
  }
  return {kind, evidence: String(evidence).slice(0, 80), password: pwsAll.length > 0, filled: Boolean(filled), button,
    form, prompt, account};
}"""

# A sign-in flow's own address (a host or a path), left once the person is in.
SIGNIN_HOST = frozenset({"login", "signin", "passport", "sso", "auth", "accounts", "account", "id", "idp"})
SIGNIN_PATH = re.compile(r"/(log-?in|sign-?in|sso|oauth\d?|authorize|auth|passport|session|challenge|2fa|mfa|otp|"
                         r"verify|checkpoint)(/|$|\?|\.)", re.IGNORECASE)

_lock = threading.Lock()


def in_flow(url: str) -> bool:
    """The address is a sign-in flow's own (its host or its path says so)."""
    parts = urlsplit(url)
    return (parts.hostname or "").split(".")[0] in SIGNIN_HOST or bool(SIGNIN_PATH.search(parts.path or "/"))


# `in_flow` as a page's script tells it of a link's address: the same hosts and paths.
_FLOW_JS = (f"(address) => {{ const u = new URL(address); return {json.dumps(sorted(SIGNIN_HOST))}"
            f".includes(u.hostname.split('.')[0]) || new RegExp({json.dumps(SIGNIN_PATH.pattern)}, 'i')"
            f".test(u.pathname || '/'); }}")
# What the model is shown of a page while the person signs in (web/pagejudge.py), and the page's own sign-in link
# for the column's “Sign in” button: a link it shows whose address is a sign-in flow's.
PAGE_JS = r"""(() => {
  const shown = (e) => { const b = e.getBoundingClientRect(); return b.width > 2 && b.height > 2; };
  const text = ((document.body && document.body.innerText) || '').replace(/\s+/g, ' ').trim();
  const flow = FLOW;
  const link = [...document.querySelectorAll('a[href]')].find((a) => shown(a) && /^https?:/.test(a.href) && flow(a.href));
  return {url: location.href, title: document.title || '', text: text.slice(0, 2500), chars: text.length,
    password: [...document.querySelectorAll('input[type=password]')].some(shown), link: link ? {href: link.href} : null};
})()""".replace("FLOW", _FLOW_JS)


def page(cdp: Callable[..., dict]) -> dict:
    """PAGE_JS on the page `cdp` reaches; {} when it did not answer."""
    try:
        answer = cdp("Runtime.evaluate", {"expression": PAGE_JS, "returnByValue": True}, timeout=8)
    except RuntimeError:
        return {}
    value = (answer.get("result") or {}).get("value")
    return value if isinstance(value, dict) else {}


def key(url: str) -> str:
    """The site an address belongs to, as the gate's allow list names it (a port kept)."""
    from mibo.web.gate import site_of
    return site_of(url if "://" in url else f"https://{url}")


def bare(site: str) -> str:
    """A site key without its port."""
    return site.rsplit(":", 1)[0] if re.search(r":\d+$", site) else site


# ---------------------------------------------------------------- the hints (SITES)

@functools.lru_cache(maxsize=1)
def hints() -> tuple[dict, ...]:
    return tuple(row for row in json.loads(SITES.read_text(encoding="utf-8"))["sites"] if isinstance(row, dict))


def hint(site: str) -> dict:
    """The hint for a site key (several rows may share a site, as Gmail and Google do: the first)."""
    return next((row for row in hints() if row["site"] == bare(site)), {})


def find(words: str) -> dict:
    """The hinted site the person named ("Douyin", "Bilibili", "Gmail", "douyin.com"), or {}."""
    said = " ".join(str(words or "").lower().split())
    if not said:
        return {}
    for row in hints():
        names = [row["name"].get("zh", ""), row["name"].get("en", ""), *row.get("also", [])]
        if any(said == n.lower() or said.replace(" ", "") == n.lower().replace(" ", "") for n in names if n):
            return row
    host = urlsplit(said if "://" in said else f"https://{said}").hostname or ""
    return next((row for row in hints() if host and (host == row["site"] or host.endswith("." + row["site"]))
                 and urlsplit(row["home"]).hostname == host), {}) or next(
        (row for row in hints() if host and (host == row["site"] or host.endswith("." + row["site"]))), {})


def named(row: dict, lang: str) -> str:
    """A hinted site's name as the brand writes it for a reader of `lang`: the hints' name in that language where
    they have one, else in the language its bundled data reads (langs.content), else its English one; "" for no
    row."""
    names = row.get("name") or {}
    return names.get(lang) or names.get(content(lang)) or names.get("en", "")


def picks(lang: str) -> list[dict]:
    """Settings' picker: the hinted sites, those in the hints' language for `lang` first, mail after."""
    first = content(lang)
    rows = sorted(hints(), key=lambda row: (bool(row.get("mail")), row.get("lang") != first))
    return [{"id": row["id"], "site": row["site"], "name": named(row, lang),
             "home": row["home"], "signin": row.get("signin") or row["home"], "mail": bool(row.get("mail")),
             "mark": mark(row["id"])} for row in rows]


def mark(ident: str) -> str:
    """The site's own icon, as a data address, or ""."""
    import base64
    path = MARKS / f"{ident}.png"
    return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode() if path.exists() else ""


def example(site: str) -> str:
    """The hint's one thing to ask the character once signed in to the site, in English for the model; "" for a
    site with none. The page's suggestion is the locales' (signin.exampleAsk)."""
    return (hint(site).get("example") or {}).get("en", "")


def _matches(present, name: str) -> bool:
    return any(p.startswith(name[:-1]) for p in present) if name.endswith("*") else name in present


def names_of(entry: dict, site: str) -> list[str]:
    """The cookie names whose presence is the site's session: learned at its sign-in here, else the hint's."""
    if entry.get("marks"):
        return list(entry["marks"])
    return [] if entry.get("hint_off") else list(hint(site).get("account_cookies") or [])


def has_session(present, site: str, entry: dict | None = None) -> bool | None:
    """Whether the cookie names `present` for the site hold its session: None when there is nothing to tell by."""
    names = names_of(entry or {}, site)
    if present is None or not names:
        return None
    return any(_matches(present, name) for name in names)


def status(entry: dict | None, present, site: str) -> str:
    """"in", "out", or "unsure" (“Not confirmed”) when the app cannot tell. `present`: the cookie names the profile holds for
    the site, or None when they could not be read."""
    entry = entry or {}
    if entry.get("gone"):
        return "out"
    held = has_session(present, site, entry)
    if held is not None:
        return "in" if held else "out"
    if entry.get("state") == "in":
        return "in" if entry.get("how") else "unsure"
    return "out"


# ---------------------------------------------------------------- what is kept per site

def _path(desktop: Path) -> Path:
    return Path(desktop) / FILE


def load(desktop: Path) -> dict:
    try:
        saved = json.loads(_path(desktop).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in saved.items() if isinstance(v, dict)} if isinstance(saved, dict) else {}


def change(desktop: Path, site: str, edit: Callable[[dict], None]) -> dict:
    """Read, change and write one site's entry as one step; the entry as written."""
    with _lock:
        saved = load(desktop)
        entry = saved.setdefault(site, {})
        edit(entry)
        Path(desktop).mkdir(parents=True, exist_ok=True)
        atomic_write_text(_path(desktop), json.dumps(saved, ensure_ascii=False, indent=1))
        return entry


def forget(desktop: Path, site: str) -> None:
    with _lock:
        saved = load(desktop)
        if saved.pop(site, None) is not None:
            atomic_write_text(_path(desktop), json.dumps(saved, ensure_ascii=False, indent=1))


def general(desktop: Path) -> dict:
    """The general switches: {name: on} for each of GENERAL, its default where the person set none."""
    try:
        saved = json.loads((Path(desktop) / GENERAL_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    return {name: saved[name] if isinstance(saved, dict) and isinstance(saved.get(name), bool) else on
            for name, on in GENERAL.items()}


def set_general(desktop: Path, name: str, on: bool) -> dict:
    """One general switch set; the switches as written."""
    with _lock:
        switches = {**general(desktop), name: on}
        Path(desktop).mkdir(parents=True, exist_ok=True)
        atomic_write_text(Path(desktop) / GENERAL_FILE, json.dumps(switches))
        return switches


def guarded(site: str, entry: dict) -> bool:
    """A site that no general switch turns background browsing or automatic sign-in on for: every site but the
    content platforms the app knows (platforms.py: video, social, communities, reading and listening), and among
    those one a mailbox's hint shares (QQ Mail's qq.com, 163 Mail's 163.com). A bank, a payment service or a mailbox
    is no platform of that catalogue, so it is guarded too."""
    from mibo.platforms import known
    return not known(bare(site)) or any(row.get("mail") for row in hints() if row["site"] == bare(site))


def _choice(entry: dict, name: str, switches: dict) -> bool:
    return entry[name] is not False if name in entry else switches[name]


def chose(desktop: Path, url: str, name: str) -> bool:
    """The choice `name` ("here", "task") for the site of `url`: the site's own, else the general switch."""
    return _choice(load(desktop).get(key(url)) or {}, name, general(desktop))


def auto(desktop: Path, url: str) -> str:
    """Their answer on “Sign in automatically” for the site of `url`: "always", "never", or "" (asked on the card); a site with no
    answer of its own is "always" while the general switch is on, unless it is guarded."""
    site = key(url)
    entry = load(desktop).get(site) or {}
    value = entry.get("auto", "")
    if value in AUTO:
        return value
    return "always" if general(desktop)["auto"] and not guarded(site, entry) else ""


def background(desktop: Path, url: str) -> bool:
    """Whether the site of `url` has its own feed browsed in the background: its card's own switch (web/sites.py;
    a wall's stop is an off), else, while it is signed in, the general switch, unless it is guarded."""
    from mibo.web import sites
    feed = (sites.load(Path(desktop).parent).get(sites.key_of(url)) or {}).get("feed")
    if isinstance(feed, dict) and "on" in feed:
        return bool(feed["on"])
    site = key(url)
    entry = load(desktop).get(site) or {}
    return (entry.get("state") == "in" and not entry.get("gone") and general(desktop)["background"]
            and not guarded(site, entry))


def signed_in(desktop: Path, url: str) -> bool:
    entry = load(desktop).get(key(url)) or {}
    return entry.get("state") == "in" and not entry.get("gone")


def connected(desktop: Path, lang: str = "en") -> list[dict]:
    """The sites signed in to here that the character may read on its own (their "task" choice), each as
    `platform` gives it. Hint rows that share a site (Google and Gmail): the one the person connected, by its home
    or its name, else the first that says where messages are."""
    out, switches = [], general(desktop)
    for site, entry in load(desktop).items():
        if entry.get("state") != "in" or entry.get("gone") or not _choice(entry, "task", switches):
            continue
        rows = [row for row in hints() if row["site"] == bare(site)]
        host = urlsplit(str(entry.get("home") or "")).hostname
        row = next((r for r in rows if urlsplit(r["home"]).hostname == host or entry.get("name") in r["name"].values()),
                   None) or next((r for r in rows if r.get("messages")), rows[0] if rows else {})
        out.append(platform(site, entry, row, lang))
    return out


def platform(site: str, entry: dict, row: dict, lang: str = "en") -> dict:
    """{"site", "name", "home", "pages"}: `pages` the hint's addresses of its messages ({"what", "url"}), empty
    where no hint says."""
    return {"site": site, "name": named(row, lang) or entry.get("name") or bare(site),
            "home": row.get("home") or entry.get("home") or f"https://{bare(site)}/",
            "pages": [page for page in row.get("messages") or [] if isinstance(page, dict) and page.get("url")]}


def kept_out(desktop: Path, url: str) -> bool:
    """A page of a signed-in site not browsed in the background: the person's own, never kept in the library or
    the browsing record."""
    return signed_in(desktop, url) and not background(desktop, url)


def home_of(url: str) -> str:
    """The site's front page as the browser reached it (its scheme and port kept)."""
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}/"


def became(desktop: Path, url: str, how: str, marks: list[str] | None = None, hint_off: bool = False,
           name: str = "") -> None:
    """Evidence of an account on the site of `url`: "signin" (the person finished its sign-in here), "session"
    (its account cookies are there) or "page". A site signed in to just now, if the person chose it among their
    platforms, has its own feed read when they agreed to that (feed.read_chosen)."""
    now = round(time.time())
    fresh = []

    def edit(entry: dict) -> None:
        if entry.get("state") != "in" or entry.get("gone"):
            fresh.append(True)
            entry.update(at=now)
            # The first time it is signed in here, Settings says so in one line, once.
            if not entry.get("told"):
                entry["fresh"] = True
        entry.update(state="in", how=how, used=now)
        entry.pop("gone", None)
        entry.setdefault("home", home_of(url))
        if name:
            entry.setdefault("name", name)
        if marks:
            entry["marks"] = sorted(marks)[:12]
        if hint_off:
            entry["hint_off"] = True
    change(desktop, key(url), edit)
    forget_wall(desktop, url)
    if fresh:
        from mibo.panels import feed
        feed.read_chosen(Path(desktop).parent, bare(key(url)))


def gone(desktop: Path, url: str) -> None:
    """The site itself said the account is gone (it sent a page of it to its sign-in): signed out."""
    def edit(entry: dict) -> None:
        entry.update(state="out", gone=True)
    change(desktop, key(url), edit)


def used(desktop: Path, url: str) -> None:
    change(desktop, key(url), lambda entry: entry.update(used=round(time.time())))


def note_flow(desktop: Path, url: str) -> None:
    """Where Settings' “Sign in” opens for a site met only in use: its sign-in page's address, without its query."""
    parts = urlsplit(url)
    site = key(url)
    if site in load(desktop):
        change(desktop, site, lambda entry: entry.setdefault("signin", f"{parts.scheme}://{parts.netloc}{parts.path}"))


def forget_wall(desktop: Path, url: str) -> None:
    from mibo import browsed
    pace = browsed.Pace(desktop)
    walls = pace.walls()
    site = situation.site_of(url)
    if walls.pop(site, None) is not None:
        atomic_write_text(pace.path, json.dumps(walls))


def signed_out(desktop: Path, site: str) -> None:
    """Signed out from Settings (its cookies gone): off the list; the person's choices for it stay."""
    def edit(entry: dict) -> None:
        entry["state"] = "out"
        for name in ("how", "at", "gone", "marks", "fresh"):
            entry.pop(name, None)
    change(desktop, site, edit)


# ---------------------------------------------------------------- the character waiting (service side)

def asker(home: Path) -> Callable[..., dict]:
    """`ask(op, timeout, **fields)` to /api/browser/signin in the running app."""
    from mibo.browsed import _ask

    def ask(op: str, timeout: float, **fields) -> dict:
        return _ask(home, "POST", "/api/browser/signin", json={"op": op, **fields}, timeout=timeout) or {
            "status": "no_app"}
    return ask


async def wait(ask: Callable[..., dict], wall: str, first: dict | None = None, say: str = "") -> dict:
    """Wait in the pane for the person to get past `wall` (sign in, pass the check); `say` is the judgment's
    sentence for them. `ask(op, timeout, **fields)` reaches /api/browser/signin in the app; `first` is its answer
    when the wait was begun already. {"status": "ok"} once the page is past it; "failed" with the person's own
    sentence when they skipped the site; else "stopped", "paused" or "handover" (no sign-in in time, or no app)
    with a line for the model."""
    began = time.monotonic()
    answer = first or await asyncio.to_thread(ask, "begin", 30, wall=wall, say=say)
    while answer.get("status") == "waiting" and time.monotonic() - began < WAIT_S:
        answer = await asyncio.to_thread(ask, "poll", POLL_S + 10)
    status = answer.get("status")
    if status == "skipped":
        # For the model, which tells the person in their language (panels/signins.SKIPPED).
        return {"status": "failed", "line": answer["said"]}
    if status == "ok" and answer.get("signed") is False:
        return {"status": "ok", "line": "[not signed in] the page moved on without a sign-in (the person closed it or "
                                        "went past it); go on signed out where the task allows, and say in one "
                                        "sentence what needs their account"}
    if status == "ok":
        return {"status": "ok", "line": "[signed in] the person got past the sign-in; the task goes on from here"}
    if status in ("stopped", "paused"):
        return {"status": status, "line": f"[{status}] the person stopped while the page waited for their sign-in"}
    await asyncio.to_thread(ask, "end", 10)
    return {"status": "handover", "line": f"the page shows a {wall} wall and no sign-in came in time; they tell you "
                                          f"once they have signed in"}


async def read_after(home: Path, url: str, said: str, page: dict) -> dict:
    """A read with the session that met a sign-in: the page comes to the pane, they sign in, and it is read once
    more; `page` as it was when they did not."""
    from mibo import browsed
    ask = asker(home)
    wall = page["error"] if page["error"] in WAITED else "sign_in"
    first = await asyncio.to_thread(ask, "read", 40, url=url, task=said or url, wall=wall)
    if first.get("status") != "waiting" or (await wait(ask, wall, first))["status"] != "ok":
        return page
    return await asyncio.to_thread(browsed.read_signed_in, home, url)


# ---------------------------------------------------------------- a sign-in box over a run's page

def judge(wall: dict, layer: dict, before: str | None, clicked: bool) -> dict:
    """A run's look at a page: `wall` as WALL_JS found it, `layer` as CHECK_JS did, `before` the sign-in prompt
    the last look of this same page saw (None for its first look), `clicked` whether the last step was a click or
    a key. A prompt over a page a visitor may read is no wall, and neither is a password form inside it, unless
    it came up right after a click (what was pressed needs an account)."""
    prompt = str(layer.get("prompt") or "")
    if wall.get("kind") == "sign_in" and prompt and layer.get("kind") != "sign_in":
        wall = {**wall, "kind": "", "evidence": ""}
    if not wall.get("kind"):
        if layer.get("kind") == "sign_in_overlay" or layer.get("evidence") == "sign-in page":
            wall = {**wall, "kind": layer["kind"], "evidence": layer.get("evidence", "")}
        elif prompt and before == "" and clicked:
            wall = {**wall, "kind": "sign_in_overlay", "evidence": f"what was pressed needs an account: {prompt}"}
    return {**wall, "prompt": prompt if not wall.get("kind") else ""}


def prompt_line(prompt: str, site: str) -> str:
    """What the model is told of a sign-in box it may close, and what the hints say of the site signed out."""
    row = hint(site)
    known = (f" About this site signed out: works: {row['open']}; needs an account: {row['walls']}."
             if row.get("open") else "")
    return (f"\n[A sign-in box is over the page (\"{prompt[:60]}\"). It is a prompt, not a wall: close it (its close "
            f"button, or press Escape) or work past it, and carry on signed out. Hand the page to the person only "
            f"when what was asked cannot be reached without an account: then say in one sentence what needs it, and "
            f"offer to do what can be done without.{known}]")
