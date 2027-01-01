"""A home's setup: model providers, the home folder, the character's persona and
picture, a key probe, and how this install spells its own command."""
from __future__ import annotations

import asyncio
import contextlib
import functools
import os
import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

import httpx2

from mibo import home as homes
from mibo.config.prompts import render_persona_template
from mibo.model import chatgpt, dialects, transport
from mibo.model.endpoints import chat_completions_url as completions_url
from mibo.store import proxies, situation
from mibo.store.storage import atomic_write_text
from mibo.text import langs

LANGS = langs.CODES
DEFAULT_NAMES = langs.DEFAULT_NAMES


# ---------------------------------------------------------------------------
# Providers
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Provider:
    key: str
    base_url: str
    model: str
    key_url: str
    # Where the provider runs a separate service for the rest of the world: its base URL and key page. An account and
    # its keys belong to one of the two.
    abroad: tuple[str, ...] = ()

    @property
    def needs_key(self) -> bool:
        return self.key not in LOCAL_PROVIDERS

    @property
    def bases(self) -> tuple[str, ...]:
        return (self.base_url, *self.abroad[:1])

    def addresses(self, region: str) -> list[tuple[str, str]]:
        """(base URL, key page) of each of its services, the one for `region` first."""
        both = [(self.base_url, self.key_url), *([self.abroad] if self.abroad else [])]
        return both if region == "CN" else both[::-1]


# Servers on this computer: no key, and what works depends on the model loaded.
LOCAL_PROVIDERS = ("ollama", "lmstudio")

# Base URLs as each vendor documents them for OpenAI-compatible chat; the ones abroad read 2026-12-23
# (docs.siliconflow.com/en/userguide/quickstart, alibabacloud.com/help/en/model-studio/regions, docs.z.ai/guides/overview/
# quick-start, platform.kimi.ai/docs/guide/start-using-kimi-api, platform.minimax.io/docs/guides/quickstart). A model is
# one its service still offers (tests/parts/catalogs/test_providers.py holds each to the bundled catalogue).
PROVIDERS: tuple[Provider, ...] = (
    Provider("openrouter", "https://openrouter.ai/api/v1",
             "openrouter/free", "https://openrouter.ai/keys"),
    # Signed in to, with no key; its models are the account's own (model/chatgpt.py).
    Provider("chatgpt", chatgpt.URL, "", ""),
    Provider("deepseek", "https://api.deepseek.com",
             "deepseek-flash", "https://platform.deepseek.com/api_keys"),
    Provider("siliconflow", "https://api.siliconflow.cn/v1",
             "deepseek-ai/DeepSeek-V4-Flash", "https://cloud.siliconflow.cn/account/ak",
             ("https://api.siliconflow.com/v1", "https://cloud.siliconflow.com/account/ak")),
    Provider("bailian", "https://dashscope.aliyuncs.com/compatible-mode/v1", "qwen3.8-flash",
             "https://bailian.console.aliyun.com/",
             ("https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
              "https://modelstudio.console.alibabacloud.com/ap-southeast-1/model/settings/api-key")),
    Provider("zhipu", "https://open.bigmodel.cn/api/paas/v4",
             "glm-4.7-flash", "https://bigmodel.cn/usercenter/proj-mgmt/apikeys",
             ("https://api.z.ai/api/paas/v4", "https://z.ai/manage-apikey/apikey-list")),
    Provider("moonshot", "https://api.moonshot.cn/v1",
             "kimi-k3.1-pro", "https://platform.kimi.com/console/api-keys",
             ("https://api.moonshot.ai/v1", "https://platform.kimi.ai/console/api-keys")),
    Provider("ark", "https://ark.cn-beijing.volces.com/api/v3", "doubao-seed-2-1-lite-260915",
             "https://console.volcengine.com/ark/region:ark+cn-beijing/apikey"),
    Provider("minimax", "https://api.minimax.cn/v1", "MiniMax-M3.1-Flash",
             "https://platform.minimax.cn/",
             ("https://api.minimax.io/v1", "https://platform.minimax.io/user-center/basic-information/interface-key")),
    Provider("qianfan", "https://qianfan.baidubce.com/v2",
             "ernie-5.1", "https://console.bce.baidu.com/iam/#/iam/apikey/list"),
    Provider("hunyuan", "https://tokenhub.tencentcloudmaas.com/v1", "hy4-flash",
             "https://console.cloud.tencent.com/tokenhub/apikey"),
    Provider("openai", "https://api.openai.com/v1", "gpt-6-luna",
             "https://platform.openai.com/api-keys"),
    Provider("anthropic", "https://api.anthropic.com/v1",
             "claude-haiku-5-5", "https://platform.claude.com/settings/keys"),
    Provider("gemini", "https://generativelanguage.googleapis.com/v1beta/openai", "gemini-3.8-flash",
             "https://aistudio.google.com/apikey"),
    Provider("xai", "https://api.x.ai/v1", "grok-4.3", "https://console.x.ai"),
    Provider("mistral", "https://api.mistral.ai/v1", "mistral-small-latest",
             "https://console.mistral.ai/api-keys"),
    Provider("groq", "https://api.groq.com/openai/v1",
             "openai/gpt-oss-120b", "https://console.groq.com/keys"),
    Provider("ollama", "http://localhost:11434/v1", "qwen3", ""),
    Provider("lmstudio", "http://localhost:1234/v1", "qwen/qwen3-8b", ""),
    Provider("other", "", "", ""),
)
PROVIDER_KEYS = tuple(p.key for p in PROVIDERS)
#: The services signed in to in the browser.
SIGN_INS = ("chatgpt", "openrouter")

# [own choice] The region an interface language stands for, when the system names none: where it is the main
# language (English: the United States; Traditional Chinese: Taiwan).
_REGION = {"en": "US", "zh": "CN", "zh-TW": "TW", "ja": "JP", "ko": "KR", "es": "ES", "fr": "FR", "de": "DE",
           "pt-BR": "BR", "ru": "RU"}

# The services whose own list of countries (read 2026-12-04 and 2026-12-23) leaves out mainland China and Russia: OpenAI
# (developers.openai.com/api/docs/supported-countries, and for ChatGPT help.openai.com/en/articles/7947663), Anthropic
# (anthropic.com/supported-countries) and Gemini (aistudio.google.com/docs/available-regions). No page read says it of another.
_UNSERVED = {"openai", "chatgpt", "anthropic", "gemini"}
_UNSERVED_IN = {"CN", "RU"}

# What a new account can use without paying, at the address and model above, as each service's own page says (read 2026-12-04,
# Zhipu's abroad 2026-12-25). "standing": within the service's limits for as long as the account is there. OpenRouter
# (openrouter.ai/docs/faq), Gemini ("Free of charge", aistudio.google.com/docs/pricing), Groq (console.groq.com/docs/
# billing-faqs), Zhipu (GLM-4.7-Flash, docs.bigmodel.cn model overview and docs.z.ai/guides/overview/pricing).
# "trial": an amount that runs out, told of the mainland's address alone. Kimi (15 yuan for new verified users,
# platform.kimi.com/docs/pricing/promotion), Ark (500k tokens, ark.volcengine.com docs free-tokens-only-mode), Qianfan
# (cloud.baidu.com/doc/qianfan), Tencent TokenHub (cloud.tencent.com/document/product/1823/130053). None: Anthropic
# (platform.claude.com pricing), Mistral (docs.mistral.ai tier), Bailian's Beijing region. Not stated: DeepSeek, OpenAI, xAI,
# MiniMax, SiliconFlow.
FREE = {"openrouter": "standing", "gemini": "standing", "groq": "standing", "zhipu": "standing",
        "moonshot": "trial", "ark": "trial", "qianfan": "trial", "hunyuan": "trial"}


def region_for(lang: str) -> str:
    """The region this computer is in, else the one the interface language `lang` stands for."""
    # A browser's Accept-Language ("zh-TW,zh;q=0.9") counts by its first tag; Windows' "Country or region"
    # (GetUserDefaultGeoName, https://learn.microsoft.com/windows/win32/api/winnls/nf-winnls-getuserdefaultgeoname).
    return situation.os_region() or _REGION[langs.normalize(re.split(r"[,;]", lang or "")[0]) or "en"]


def serves(provider: Provider, region: str) -> bool:
    """False where the service's own list of countries leaves the region out."""
    return not (provider.key in _UNSERVED and region in _UNSERVED_IN)


def free_in(provider: Provider, region: str) -> str:
    """The FREE a new account in `region` has at the address used there, "" for none known."""
    kind = FREE.get(provider.key, "")
    if not serves(provider, region) or (kind == "trial" and provider.addresses(region)[0][0] != provider.base_url):
        return ""
    return kind


def provider_named(key: str) -> Provider:
    for provider in PROVIDERS:
        if provider.key == key:
            return provider
    raise ValueError(f"unknown provider {key!r}; one of {', '.join(PROVIDER_KEYS)}")


def _same_url(a: str, b: str) -> bool:
    return bool(a) and a.strip().rstrip("/").lower() == b.strip().rstrip("/").lower()


def provider_for_base(base_url: str) -> Provider | None:
    """The preset serving `base_url`, at either of its addresses, also when it was written without /v1."""
    if chatgpt.serves(base_url):
        return provider_named("chatgpt")
    base_url = base_url.strip().rstrip("/")
    return next((provider for provider in PROVIDERS for base in provider.bases if base and (
        _same_url(base_url, base) or _same_url(base_url + "/v1", base) or _same_url(base_url, base + "/v1"))), None)


# ---------------------------------------------------------------------------
# Keys
# ---------------------------------------------------------------------------

def mask_secret(value: str) -> str:
    """Enough of a key to recognise it, never enough to use it."""
    if len(value) >= 12:
        return f"{value[:3]}…{value[-4:]}"
    return "…"


# ---------------------------------------------------------------------------
# Persona
# ---------------------------------------------------------------------------

TEMPLATE = "template"
# Mibo, which a new home starts as, and the basic persona to write one's own from; every other character is a pack
# (skills/characters.py).
MIBO = "mibo"
MIBO_NAME = "Mibo"
PERSONA_KEYS = (MIBO, TEMPLATE)


# PERSONA_AVATAR for the picture the person chose, kept in the home as avatar.<ext>.
OWN_AVATAR = "own"
OWN_AVATAR_TYPES = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp"}


def own_avatar(home: Path) -> Path | None:
    """The home's own picture, when it holds one that is a plain file."""
    for kind in OWN_AVATAR_TYPES:
        path = home / f"avatar.{kind}"
        if path.is_file() and not path.is_symlink():
            return path
    return None


NAME_LINE = {"en": "Your name is {name}.", "zh": "你叫{name}。", "zh-TW": "你叫{name}。",
             "ja": "あなたの名前は{name}です。", "ko": "당신의 이름은 {name}입니다.",
             "es": "Te llamas {name}.", "fr": "Tu t'appelles {name}.",
             "de": "Du heißt {name}.", "pt-BR": "Seu nome é {name}.",
             "ru": "Тебя зовут {name}."}


def _normal(text: str) -> str:
    return text.replace("\r\n", "\n").strip()


def persona_source(key: str, lang: str) -> Path:
    if key == TEMPLATE:
        return homes.resource("data", f"persona.example.{lang}.txt")
    return homes.resource("data", "personas", lang, f"{key}.txt")


def render_persona(text: str, *, name: str, lang: str, admin_name: str = "",
                   admin_relationship: str = "") -> str:
    """A persona document ready for the model, rendered as the agent renders
    it, plus a name line when the text never names the character."""
    out = render_persona_template(_normal(text), bot_name=name, admin_name=admin_name,
                                  admin_relationship=admin_relationship, lang=lang)
    if "{bot_name}" not in text:
        out = NAME_LINE.get(lang, NAME_LINE["en"]).format(name=name) + "\n" + out
    return out + "\n"


def shape(raw: str, lang: str) -> tuple[str, re.Pattern]:
    """A character's text as it is, and as a home holds it under any name (render_persona), the name the pattern's group."""
    sentinel = "\x00NAME\x00"
    pattern = re.escape(_normal(render_persona(raw, name=sentinel, lang=lang)))
    pattern = pattern.replace(re.escape(sentinel), r"(.+?)", 1).replace(re.escape(sentinel), r"\1")
    return _normal(raw), re.compile(pattern)


def held(text: str, shapes) -> tuple[str, str, str] | None:
    """(key, lang, name) of the one of `shapes`, (key, lang, its shape) each, that a home's persona `text` is, unedited."""
    norm = _normal(text)
    for key, lang, (raw, pattern) in shapes:
        if norm == raw:
            return key, lang, ""
        if found := pattern.fullmatch(norm):
            return key, lang, found[1]
    return None


def shipped_persona(text: str) -> tuple[str, str, str] | None:
    """(key, lang, name) when `text` is a shipped character as this setup
    writes it, or None when someone has edited it."""
    return held(text, _shipped_shapes(str(homes.resource("data"))))


@functools.lru_cache(maxsize=2)
def _shipped_shapes(data_dir: str) -> tuple:
    """Every shipped character under `data_dir`, for `held`. Read once: the local page asks on every poll."""
    return tuple((key, lang, shape(persona_source(key, lang).read_text(encoding="utf-8"), lang))
                 for lang in LANGS for key in PERSONA_KEYS if persona_source(key, lang).is_file())


def persona_text(key: str, *, name: str, lang: str, admin_name: str = "",
                 admin_relationship: str = "") -> str:
    source = persona_source(key, lang)
    if not source.is_file():
        source = persona_source(key, "en")
    return render_persona(source.read_text(encoding="utf-8"), name=name, lang=lang,
                          admin_name=admin_name, admin_relationship=admin_relationship)


def write_text(home: Path, text: str) -> bool:
    """Write persona.txt; False when it already is that."""
    path = home / "persona.txt"
    if path.is_file() and _normal(path.read_text(encoding="utf-8")) == _normal(text):
        return False
    atomic_write_text(path, text)
    return True


def write_persona(home: Path, key: str, *, name: str, lang: str, admin_name: str = "",
                  admin_relationship: str = "") -> bool:
    """Write persona.txt as `key` for this name; False when it already is that."""
    return write_text(home, persona_text(key, name=name, lang=lang, admin_name=admin_name,
                                         admin_relationship=admin_relationship))


# ---------------------------------------------------------------------------
# Key probe
# ---------------------------------------------------------------------------

# What a probe that was sent and got no answer in its time is told by.
LATE = "no answer in time"


@dataclass
class Probe:
    url: str
    status: int          # 0 when nothing answered
    detail: str = ""

    @property
    def ok(self) -> bool:
        return self.status == 200

    @property
    def late(self) -> bool:
        return not self.status and self.detail == LATE


def _post(url: str, api_key: str, payload: dict, timeout: float) -> tuple[int, str]:
    """One request through the library, the certificates and the proxies a message goes by (model/transport.py), so what
    answers it answers the messages. A redirect is not followed: the key is for this address."""
    try:
        with httpx2.Client(trust_env=not proxies.loopback(url), timeout=timeout) as client:
            answer = client.post(url, json=payload, headers={"Authorization": f"Bearer {api_key}"})
    except httpx2.ReadTimeout:
        return 0, LATE
    except httpx2.HTTPError as exc:
        return 0, str(exc)[:240]
    return answer.status_code, "" if answer.is_success else " ".join(answer.text.split())[:240]


def probe_key(base_url: str, api_key: str, model: str, timeout: float = 30) -> Probe:
    """One tiny chat completion at the URL the agent will use."""
    url = completions_url(base_url)
    if dialects.wire(url):
        # Spoken to in another wire than chat completions: asked through its adapter (transport.completions).
        return asyncio.run(_probe_plan(url, api_key, model, timeout))
    messages = [{"role": "user", "content": "Reply with OK."}]
    status, detail = _post(url, api_key, {"model": model, "max_tokens": 1,
                                          "messages": messages}, timeout)
    if status == 400 and "max_tokens" in detail:
        # Reasoning models refuse max_tokens; ask again without a limit.
        status, detail = _post(url, api_key, {"model": model, "messages": messages}, timeout)
    return Probe(url, status, detail)


async def _probe_plan(url: str, api_key: str, model: str, timeout: float) -> Probe:
    """The same at the ChatGPT plan, which streams every answer and shows what the plan allows only in one. No more is asked
    than a model there must take: an effort it does not have would end the sign-in."""
    import openai  # noqa: PLC0415 heavy

    try:
        answer = await transport.completions(url, api_key).create(
            model=model, messages=[{"role": "user", "content": "Reply with OK."}], timeout=timeout)
    except openai.APIStatusError as error:
        return Probe(url, error.status_code, " ".join(error.response.text.split())[:240])
    except openai.APIError as error:
        late = isinstance(error, openai.APITimeoutError) and not isinstance(error.__cause__, httpx2.ConnectTimeout)
        return Probe(url, 0, LATE if late else str(error)[:240])
    finally:
        await transport.client(url, api_key).close()
    # An answer that began and then failed is no refusal of the request: the service's own trouble, or the plan's limit.
    failed = answer.get("error")
    return Probe(url, 500, str(failed.get("code"))) if failed else Probe(url, 200)


# ---------------------------------------------------------------------------
# How to run mibo on this machine
# ---------------------------------------------------------------------------

@dataclass
class Launcher:
    """The interpreter that has mibo's dependencies, and how to spell
    its commands for the person reading the next steps."""
    python: str
    home: Path

    @property
    def in_checkout(self) -> bool:
        return homes.is_checkout()

    def _home_args(self) -> list[str]:
        # A home other than the one a bare command finds needs saying.
        usual = homes.CHECKOUT if self.in_checkout else homes.default_home()
        if os.environ.get("AGENT_HOME", "").strip() or _resolved(self.home) != _resolved(usual):
            return ["--home", str(self.home)]
        return []

    def argv(self, sub: str) -> list[str]:
        return [self.python, "-m", "mibo", *self._home_args(), sub]

    def cwd(self) -> str | None:
        # `-m mibo` finds the package from a checkout's root.
        return str(homes.CHECKOUT) if self.in_checkout else None

    def shown(self, sub: str) -> list[str]:
        """The lines to type, ready to copy."""
        extra = " ".join(_quote(a) for a in self._home_args())
        tail = f"{extra} {sub}" if extra else sub
        if self.in_checkout:
            python = Path(self.python)
            with contextlib.suppress(ValueError):
                python = python.relative_to(homes.CHECKOUT)
            return [f"cd {_quote(str(homes.CHECKOUT))}",
                    f"{_program(str(python))} -m mibo {tail}"]
        if shutil.which("mibo"):
            return [f"mibo {tail}"]
        launcher = _started_by_launcher()
        if launcher:
            return [f"{_program(launcher)} {tail}"]
        return [f"{_program(self.python)} -m mibo {tail}"]


def _started_by_launcher() -> str | None:
    """The `mibo` script that started this process, when it was one (a venv
    run by its full path without being activated)."""
    started = Path(sys.argv[0]) if sys.argv and sys.argv[0] else None
    if started is None or started.name.lower() not in ("mibo", "mibo.exe"):
        return None
    beside = Path(sys.executable).parent
    for candidate in (started, started.with_name("mibo.exe"),
                      beside / "mibo.exe", beside / "mibo"):
        if candidate.is_file():
            return str(candidate)
    return None


def command(sub: str, home: Path | None = None) -> str:
    """`sub` as this install spells it, on one line, for a hint inside a sentence."""
    return Launcher(python=sys.executable, home=home or homes.find_home()).shown(sub)[-1]


def _resolved(path: Path) -> Path:
    return Path(path).expanduser().resolve()


def _quote(text: str) -> str:
    return f'"{text}"' if " " in text else text


def _program(path: str) -> str:
    """`path` as the first word of a command; PowerShell needs `&` to run a quoted path."""
    if " " in path and os.name == "nt" and "PROMPT" not in os.environ:
        return f'& "{path}"'
    return _quote(path)
