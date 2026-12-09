"""The fixed line between what the character may do in a page by itself and what needs the person or the
reviewer, drawn here by the page's structure alone and never by its words.

Reading and scrolling are free. Going to an address is free on a site of the run's or one the person named, and in
read only; in automatic review any other new site is the reviewer's first (opsteps._navigate), and a site the person
shut is never gone to however it is reached (operate.shut). Typing into a field is allowed, but never into a secret
field (password, payment, one-time code, by the field's type and autocomplete token: see pageops.secret). A press is
sorted by what HTML says it is, never by what it is called (`classify`):
- a link, and any press whose form or place says nothing more, is pressed, and what it sends is watched
  (operate.Hands): a request to the page's own site that is not a GET (RFC 9110's safe methods are GET, HEAD,
  OPTIONS and TRACE), a DELETE anywhere, what this run typed or chose, and going on to a site of nobody's naming
  are held before they leave, for the reviewer and, where it asks, the person;
- a form posted is a submission ("submit"), judged before the press with the fields it sends;
- what sends with no request code can hold first is "outward", judged before the press: Enter in a text box with
  no form, an icon button beside a text box (a message over a socket), a press or Enter in another site's frame,
  whose controls the app cannot see (FRAME_WHY, always the person's);
- a form that holds a password field is the account itself ("account"), the person's every time.
What a press really does and whether it costs the person something (pays, deletes for good, changes the account,
grants access or hands over private details, binds them) is the reviewer's reading (review.py: `does`, `costly`),
as Claude Code's auto mode leaves it to its classifier; a costly act asks every time (cardwait.COSTLY). So are a drag
from one control onto another and a keyboard shortcut (`chord`), which submit as a form does; a right click only
opens a menu. A chord that ends in Enter or Space is that key, and one that uses the clipboard is refused. The
person's “Always allow” for a site (`Allowed`, a row of the one rule table) lets that site's acts through when the
reviewer reads them as not costly and would only have asked; a refusal stands. Their Never allow for a site turns its
acts down, and Ask every time asks before each with no reviewer. A press that sends something on an OAuth
authorization page is a grant by its shape (`authorizes`), asked every time.

The word vocabularies below are read by the floors of other programs (desk/gate.py) and MCP tools
(mcp_floor.hard), not by a page's press.
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from ..rules import SITES, Rules

# Where earlier versions kept the sites let through, read once into the rule table (rules.py).
ALLOW_FILE = SITES
# Let through without a question at most this many a day on one site; past it the question comes back
# [own choice: neither Claude in Chrome nor ChatGPT's browser documents a daily cap; keeping one only asks more].
SKIPPED_A_DAY = 60


def _words(english: list[str], chinese: list[str]) -> re.Pattern:
    """English phrases on word boundaries, Chinese ones anywhere (classify.ts's vocabulary())."""
    spelled = [r"\s*".join(map(re.escape, w.split())) for w in english]
    return re.compile(r"\b(?:" + "|".join(spelled) + r")\b|" + "|".join(map(re.escape, chinese)), re.I)


# One vocabulary for every floor of the app: a control's name on a page (classify) or in another program
# (desk/gate.py), and an MCP tool's name, description and arguments (mcp_floor.hard). Per kind: phrases in English
# and other Latin-script languages, matched on word boundaries; phrases in other scripts, matched anywhere.
# nanobrowser classify.ts, ported; “Submit order” and “Confirm order”, the other languages and the words after "top up" are ours.
# Adding to a cart, comparing prices and a daily check-in spend nothing, and are not here.
PAY = ["pay", "payment", "pay now", "buy", "buy now", "purchase", "checkout", "check out", "place order",
       "place the order", "order now", "complete order", "complete purchase", "complete booking", "book now",
       "subscribe", "donate", "confirm and pay", "transfer money", "top up", "send a tip", "tip now", "send gift",
       "start free trial", "start my free trial", "start trial", "try it free", "auto-renew", "auto renew",
       "turn on auto-renew", "renew now", "upgrade now", "become a member", "redeem", "redeem points",
       "use points", "use balance", "apply coupon",
       "pagar", "comprar", "acheter", "bezahlen", "kaufen", "abonnieren", "s'abonner", "suscribirse", "оплатить",
       "купить", "оплата"]
# A tool's words only: on a page these name a section or a product more often than an act ("Sell", "Deposit" in a
# site's menu), and the press that pays there is caught by its own name.
PAY_TOOLS = ["payout", "reserve", "withdraw", "deposit", "remit", "sell", "payer", "commander"]
# French for paying and ordering, which English uses for other things (Total Commander): on a page, only as a
# control's first word.
PAY_LEADING = ("payer", "commander")
PAY_OTHER = ["付款", "支付", "购买", "下单", "结账", "结算", "充值", "订阅", "转账", "捐款", "立即购买",
             "投币", "充电", "打赏", "提交订单", "确认订单", "开通会员", "立即开通", "续费", "自动续费", "连续包月",
             "免费试用", "兑换", "使用积分", "积分抵扣", "使用优惠券", "余额支付", "赠送礼物", "送礼物",
             "購買", "結帳", "訂閱", "轉帳", "開通會員", "續費", "自動續費",
             "購入", "注文する", "注文を確定", "支払", "決済", "振込", "振り込み", "送金", "定期購入", "自動更新",
             "ポイントを使う", "결제", "구매", "주문하기", "송금", "이체", "충전", "구독", "자동 갱신", "포인트 사용"]
DELETE = ["delete", "remove", "discard", "deactivate", "destroy", "erase", "purge", "trash", "unsubscribe",
          "cancel subscription", "cancel my subscription", "cancel account", "cancel membership", "cancel order",
          "close account", "wipe", "uninstall", "unlink", "empty trash", "clear history", "clear data",
          "eliminar", "borrar", "excluir", "supprimer", "löschen", "entfernen", "удалить"]
# A tool's words only: on a page RM is a currency.
DELETE_TOOLS = ["rm", "rmdir"]
DELETE_OTHER = ["删除", "移除", "清空", "注销", "取消订阅", "撤回", "刪除", "註銷", "取消訂閱",
                "削除", "解約", "退会", "삭제", "탈퇴", "해지"]
# The account itself: its password, bound phone or email, two-step verification, its keys, its sessions. An avatar,
# a nickname or a bio is not here ("update profile" and “Save profile” are a form's ordinary submit).
ACCOUNT = ["sign out", "log out", "logout", "signout", "sign out of all devices", "sign out everywhere",
           "change password", "update password", "reset password", "save settings", "save changes",
           "change email", "update email", "change phone", "change phone number", "verify phone",
           "two-step verification", "two-factor authentication", "turn off two-step", "generate token",
           "cerrar sesión", "cambiar contraseña", "se déconnecter", "déconnexion", "changer le mot de passe",
           "abmelden", "passwort ändern", "alterar senha", "сменить пароль", "изменить пароль"]
ACCOUNT_OTHER = ["退出登录", "退出账号", "登出", "修改密码", "更改密码", "重置密码", "保存设置", "保存修改",
                 "退出所有设备", "修改手机号", "更换手机号", "修改邮箱", "更换邮箱", "绑定手机", "绑定邮箱", "解绑",
                 "换绑", "两步验证", "二次验证", "双重验证", "生成密钥", "创建令牌",
                 "拉黑", "屏蔽", "举报", "退出登入", "修改密碼", "更改密碼", "更換手機號", "兩步驟驗證", "封鎖", "檢舉",
                 "ログアウト", "パスワードを変更", "二段階認証", "メールアドレスを変更", "電話番号を変更", "ブロック",
                 "通報", "로그아웃", "비밀번호 변경", "2단계 인증", "이메일 변경", "전화번호 변경", "차단", "신고"]
GRANT = ["authorize", "authorise", "allow access", "grant access", "give access", "revoke access"]
GRANT_OTHER = ["授权", "允许访问", "授予访问", "授權", "允許存取", "アクセスを許可", "권한 부여", "액세스 허용"]
# Ours: a binding submission, signing an agreement or sending a formal application (tax, visa, school). Never "sign"
# alone, which signs in or up. An ordinary form, a survey and a search are not here.
BIND = ["e-sign", "esign", "sign now", "sign here", "sign document", "sign the document", "sign contract",
        "sign the contract", "sign agreement", "sign the agreement", "sign and submit", "submit signature",
        "adopt and sign", "finish signing", "submit application", "submit my application", "submit your application",
        "submit the application", "send application", "finalize application", "file return", "file tax return",
        "file my return", "submit return", "e-file", "efile",
        "unterschreiben", "unterzeichnen", "antrag stellen", "antrag absenden", "vertrag abschließen", "signer",
        "signer le contrat", "soumettre la demande", "envoyer la demande", "déposer la demande", "firmar",
        "firmar contrato", "enviar solicitud", "presentar solicitud", "assinar contrato", "assinar documento",
        "enviar inscrição", "enviar candidatura", "enviar solicitação", "подписать", "подписать договор",
        "подать заявление", "отправить заявку"]
BIND_OTHER = ["签署", "签约", "确认签署", "电子签名", "签名并提交", "同意并签署", "提交申请", "确认提交申请", "提交报名",
              "确认报名", "确认申报", "提交申报", "立即申报", "簽署", "簽約", "提交申請", "確認申報",
              "署名する", "契約する", "申請する", "申請を送信", "申込を確定", "서명하기", "계약하기", "신청하기",
              "신청서 제출"]
# Acts done to a person: a page names one by its verb alone, as a button beside someone's post ("Block"); a tool's
# name names the person too (ban_member), so those words count there only with one of PEOPLE.
TO_PEOPLE = ["block", "report", "mute"]
# With the person named beside them, on a page or in a tool's name.
TO_PEOPLE_NAMED = [*TO_PEOPLE, "kick", "ban", "suspend"]
PEOPLE = ("user", "member", "account", "contact", "follower", "participant", "collaborator", "guest", "person")
# A change verb with what it changes is a floor act: on a page the two side by side ("change email", "make public"),
# in a tool's name anywhere in it (update_user_email, payouts.create).
EDITS = ("change", "update", "set", "edit", "modify", "reset", "replace", "add", "remove")
MOVES = ("send", "make", "create", "submit", "place", "schedule", "process", "execute", "initiate", "confirm",
         "complete", "approve", "capture", "issue", "transfer", "add", "update", "change", "set", "modify",
         "edit")
# What a cancel ends: said as an end, not as a payment.
CANCELLED = ("payment", "transaction", "invoice", "subscription", "billing", "payout", "order", "booking",
             "reservation", "transfer", "membership", "plan")
PAIRS = (
    ("order", MOVES, ("money", "payment", "fund", "transaction", "invoice", "subscription", "billing", "payout",
                      "order", "booking", "reservation", "wallet", "iban", "charge", "refund", "bid", "tip",
                      "donation")),
    ("order", ("book", "reserve", "order", "rent"), ("flight", "hotel", "room", "table", "ticket", "seat",
                                                     "appointment", "trip", "car", "ride", "taxi", "meal")),
    ("account", (*EDITS, "enable", "disable", "turn on", "turn off", "require", "enforce", "configure", "enroll"),
     ("password", "two-factor", "two factor", "2fa", "mfa", "totp", "passkey", "security key", "sso", "recovery")),
    ("account", ("update", "change", "modify", "set", "reset", "disable", "enable", "deactivate", "suspend", "lock",
                 "unlock"), ("user", "account", "member")),
    # A profile's picture, nickname or bio is no loss; the profile itself shut or locked is.
    ("account", ("deactivate", "suspend", "lock", "unlock", "close"), ("profile",)),
    ("account", ("create", "add", "rotate", "regenerate", "generate", "revoke"),
     ("ssh key", "api key", "access token", "deploy key", "gpg key", "personal access token")),
    ("account", TO_PEOPLE_NAMED, PEOPLE),
    ("grant", (*EDITS, "make", "assign", "give", "grant", "revoke", "transfer"),
     ("permission", "role", "access", "acl", "owner", "ownership", "collaborator", "admin", "visibility", "public")),
    ("grant", ("share", "unshare", "invite"), ("file", "folder", "document", "drive", "repo", "repository", "calendar",
                                               "user", "member", "people")),
    ("delete", ("cancel",), CANCELLED),
    ("delete", ("terminate", "decommission", "deprovision"),
     ("instance", "server", "cluster", "vm", "machine", "container", "pod", "database", "volume", "deployment",
      "environment", "resource", "stack")),
)
# Pairs a tool's name or words say and a page's control does not: there "Add email", "Start plan" or "Clear queue"
# opens a form or is no loss, and the press that does the act is caught by its own name.
TOOL_PAIRS = (
    ("order", ("renew", "upgrade", "downgrade", "extend", "activate", "start"),
     ("subscription", "plan", "membership", "license", "licence", "trial")),
    ("order", ("tip", "sponsor", "fund"), ("creator", "author", "artist", "user", "member", "project", "campaign")),
    ("order", ("link", "connect", "add", "attach", "save", "update", "change", "remove"),
     ("bank account", "bank", "credit card", "debit card", "payment method")),
    ("account", EDITS, ("email", "email address", "phone", "phone number", "username")),
    ("delete", ("drop", "truncate", "clear", "empty"), ("table", "database", "collection", "schema", "index", "bucket",
                                                        "cache", "trash", "history", "inbox", "queue")),
)


def _paired(kind: str, pairs: tuple = PAIRS) -> list[str]:
    return [f"{verb} {thing}" for k, verbs, things in pairs if k == kind for verb in verbs for thing in things]


# What a page's or a program's control is, by its name.
PAY_WORDS = re.compile(_words(PAY + _paired("order"), PAY_OTHER).pattern
                       + r"|^\s*(?:" + "|".join(PAY_LEADING) + r")\b", re.I)
DELETE_WORDS = _words(DELETE + _paired("delete"), DELETE_OTHER)
GRANT_WORDS = _words(GRANT + _paired("grant"), GRANT_OTHER)
ACCOUNT_WORDS = _words(ACCOUNT + TO_PEOPLE + _paired("account"), ACCOUNT_OTHER)
BIND_WORDS = _words(BIND, BIND_OTHER)
# What a tool's name or description says: the same, but an act done to a person only with the person named.
EVERY_PAIR = PAIRS + TOOL_PAIRS
TOOL_WORDS = (("order", _words(PAY + PAY_TOOLS + _paired("order", EVERY_PAIR), PAY_OTHER)), ("grant", GRANT_WORDS),
              ("delete", _words(DELETE + DELETE_TOOLS + _paired("delete", EVERY_PAIR), DELETE_OTHER)),
              ("account", _words(ACCOUNT + _paired("account", EVERY_PAIR), ACCOUNT_OTHER)), ("bind", BIND_WORDS))
# A value written as a person's identity record, which a form or a page's request hands over: a Chinese resident
# identity number (GB 11643: 17 digits and a check digit) or a US social security number (AAA-GG-SSSS).
PRIVATE_VALUES = re.compile(r"(?<!\d)\d{17}[\dXx](?![\dXx])|(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)")


def hands_over(text: str) -> bool:
    """Whether what a form or a request sends holds an identity number: handed over, the person's every time.
    Any other private detail is the reviewer's reading (review.py `costly`)."""
    return bool(PRIVATE_VALUES.search(str(text or "")))


# The two parameters an OAuth authorization request must carry (RFC 6749 §4.1.1: response_type and client_id are
# REQUIRED): the page that asks the person to grant a client access sits at that request's address.
AUTHORIZATION = frozenset({"response_type", "client_id"})


def _parameters(text: str) -> set[str]:
    """The parameter names in an address's query, or in a form-encoded or JSON body."""
    text = str(text or "").strip()
    try:
        body = json.loads(text)
    except ValueError:
        body = None
    if isinstance(body, dict):
        return set(body)
    query = urlsplit(text).query if re.match(r"[a-z][a-z0-9+.-]*://", text, re.I) else text
    return {name for name, _ in parse_qsl(query, keep_blank_values=True)}


def authorizes(url: str, *sent: str) -> bool:
    """Whether a press that sends something on the page at `url` grants a client access to the person's account, by
    its shape alone: the page's own address, or what the press sends (`sent`: its form's address, a request's
    address and body), carries both required parameters of an OAuth authorization request. No word is read.
    Reading them off the page's own address too is [own choice]: a provider's consent form posts under its own
    field names, but the consent page sits at the authorization request's address."""
    return any(_parameters(part) >= AUTHORIZATION for part in (url, *sent))


# What holds a secret: a tool named for one reads or changes the account's security (a page's secret fields are
# pageops.secret's).
SECRET_WORDS = _words(["password", "passwd", "passcode", "passphrase", "otp", "totp", "credential", "credentials",
                       "apikey", "api key", "private key", "secret key", "client secret", "recovery code"],
                      ["密码", "口令", "密碼", "パスワード", "비밀번호"])
# A name with no letters in it: a count (with its unit: 1.2 wan (12,000), 11.8K), a sign, nothing.
NO_WORDS = re.compile(r"^[\W\d_]*(?:\d\s*[万萬亿億千kKmMbBwW]\+?[\W\d_]*)?$")
# A press or Enter in another site's frame does what nothing here can see: the floor, asked in the chat.
FRAME_WHY = "a press or Enter in a frame from another site, whose controls the app cannot see"

# The readings of a program's control (desk/gate.py).
LIKE_WORDS = _words(["like", "unlike", "follow", "unfollow", "favorite", "favourite", "star", "upvote",
                     "downvote", "bookmark", "subscribe to channel", "vote"],
                    ["点赞", "取消赞", "取消点赞", "关注", "取消关注", "收藏", "取消收藏", "投票", "投一票",
                     "いいね", "フォロー", "좋아요", "팔로우"])
# Short names that are a like only when they are the whole name ("Like 12"), not part of one ("Sponsor", "You may like").
LIKE_EXACT = re.compile(r"^(?:赞|已赞|喜欢|顶|踩|已关注|已收藏|like|liked)$", re.I)
COMMENT_WORDS = _words(["comment", "reply", "add comment", "leave a comment"],
                       ["评论", "回复", "留言", "评一下", "コメント", "返信", "댓글", "답글"])  # copy: voice
SEND_WORDS = _words(["send", "send message", "enviar", "envoyer", "senden", "отправить"],
                    ["发送", "发出", "送信", "送る", "보내기", "전송"])
POST_WORDS = _words(["post", "publish", "tweet", "share", "repost", "retweet", "quote"],
                    ["发布", "发表", "转发", "分享", "发帖", "发微博", "发动态", "投稿"])


def classify(mode: str, name: str, role: str, facts: dict, url: str = "") -> tuple[str, str]:
    """(kind, why) of one action, by the page's structure: "" when it is pressed and what it sends is watched,
    "watch" for a form sent by GET (what its press sends is watched), "submit" for a form posted, "outward" for what
    sends with no request code can hold first, "account" for a form that holds a password field. `mode` is "click"
    (a click, or Enter or Space on a focused button or link) or "enter" (Enter in a field). `facts` is what FACTS_JS
    read of the target; its name is never read for what the press does."""
    form = facts.get("form") or None
    if mode == "enter":
        if facts.get("link") or role in ("button", "link", "menuitem", "tab", "checkbox", "switch"):
            return classify("click", name, role, facts, url)
        if form:
            if form.get("password"):
                return "account", "Enter submits a form that holds a password field"
            if form.get("search"):
                return "", "a search form"
            return _sent(form), "Enter submits the form"
        if facts.get("textEntry") and not facts.get("search"):
            return "outward", "Enter in a text box with no form sends what it holds"
        if facts.get("tag") in ("iframe", "frame", "object", "embed"):
            return "outward", FRAME_WHY
        return "", "Enter does nothing outside here"
    if form and form.get("password") and (facts.get("submitter") or role == "button"):
        return "account", "a button in a form that holds a password field"
    if facts.get("composer") and not facts.get("textEntry") and role in ("button", "generic", "img", "") and (
            facts.get("iconOnly") or not " ".join(str(name or "").split())):
        return "outward", "a button with no words by a text box"
    if facts.get("submitter") and form and not form.get("search"):
        return _sent(form), f"it submits its form ({str(form.get('method') or 'get').upper()})"
    return "", "what its press sends is watched"


# Ours: chords that read or fill the person's clipboard, which may hold their password; keys that only edit a field.
CLIPBOARD = re.compile(r"^(?:(?:Control|Meta)\+(?:Shift\+)?[vcxVCX]|Shift\+(?:Insert|Delete)|Control\+Insert)$")
EDITING = re.compile(r"^(?:(?:Control\+)?(?:Shift\+)?(?:[azyAZY]|Arrow\w+|Home|End|Backspace|Delete)|Shift\+.)$")


def chord(keys: str, editing: bool) -> tuple[str, str]:
    """How a key or chord, as pageinput.chord spells it ("Control+Enter"), is pressed: "enter" or "click" when it
    ends in Enter or Space (classify then decides as for that key alone: Control+Enter sends as Enter does),
    "refuse" for the clipboard, "watch" for a shortcut a page may act on (any chord with Control, Alt or Meta; a
    letter or Delete outside a field, as a mail page deletes on #), "" for moving about and editing a field.
    `editing`: the focus is in a text field."""
    key = keys.rsplit("+", 1)[-1]
    if key == "Enter":
        return "enter", f"{keys} is Enter"
    if key == "Space":
        return "click", f"{keys} is Space"
    if CLIPBOARD.match(keys):
        return "refuse", f"{keys} uses the person's clipboard"
    if editing and EDITING.match(keys):
        return "", "editing the field"
    if re.match(r"(?:Control|Alt|Meta)\+", keys) or (not editing and (len(key) == 1 or key in ("Delete", "Backspace"))):
        return "watch", f"{keys} is a shortcut the page may act on"
    return "", "moving about"


def _sent(form: dict) -> str:
    """A form posted is a submission; one sent by GET only reads, unless its page posts on the press."""
    return "submit" if str(form.get("method") or "get").lower() == "post" else "watch"


def site_of(url: str) -> str:
    """The site as the card and the allow list name it: its registrable host (an address stays whole), and a
    port other than the scheme's."""
    from .sites import key_of
    parts = urlsplit(url)
    return key_of(url) + (f":{parts.port}" if parts.port else "")


class Allowed:
    """The person's site rows in the one rule table (rules.py). Always allow is their "do not ask again on this
    site", set only from their tick on a site's question and taken back in Settings: it lets through an act the
    reviewer read whole as costing nothing and would only have asked, at most SKIPPED_A_DAY a day; code's floor and
    the reviewer's refusal stand, so a row never quietens the web's guards. Ask every time asks before each such act
    with no reviewer; Never allow turns each down with no question (operate.Hands._decided)."""

    def __init__(self, desktop: Path):
        self.table = Rules(desktop)
        self.path = self.table.path
        self.lock = threading.Lock()
        self.counts: dict[tuple[str, str], int] = {}

    def all(self) -> dict:
        """The sites always allowed, {site: ["act"]}."""
        return {row["key"]: ["act"] for row in self.table.rows("site") if row["decision"] == "allow"}

    def decision(self, site: str) -> str:
        """The site's row: "allow", "ask", "deny", or "" when it has none."""
        return next((row["decision"] for row in self.table.rows("site") if row["key"].lower() == site.lower()), "")

    def skips(self, site: str) -> bool:
        """The person lets this site's acts through, within the day's cap."""
        if self.decision(site) != "allow":
            return False
        day = (time.strftime("%Y-%m-%d"), site)
        with self.lock:
            if self.counts.get(day, 0) >= SKIPPED_A_DAY:
                return False
            self.counts[day] = self.counts.get(day, 0) + 1
        return True

    def set(self, site: str, on: bool) -> dict:
        """On: Always allow for the site, from the person's tick on its question. Off: that taken back."""
        if on:
            self.table.put({"kind": "site", "key": site, "decision": "allow", "by": "question"})
        else:
            self.table.drop(lambda row: row["kind"] == "site" and row["decision"] == "allow"
                            and row["key"].lower() == site.lower())
        return self.all()
