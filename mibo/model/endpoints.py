"""Which OpenAI-compatible endpoint a call goes to, and its URL spelling."""
import re
from urllib.parse import SplitResult, urlsplit, urlunsplit

from mibo.model import chatgpt, dialects


def endpoint_for(model: str, *, primary_model: str, fallback_model: str,
                 base_url: str, api_key: str, fallback_base_url: str = "",
                 fallback_api_key: str = "") -> tuple[str, str]:
    """(base URL, API key) of the endpoint that serves `model`: the fallback's for the fallback model by name, else the
    primary's. The primary's key goes only to the primary's scheme, host and port; a keyless fallback elsewhere gets none."""
    if fallback_model and model == fallback_model and model != primary_model:
        if fallback_api_key:
            return fallback_base_url or base_url, fallback_api_key
        # Same scheme, host and port: a plain-http or other-port fallback on that host gets no key.
        fall, prim = urlsplit(fallback_base_url.strip()), urlsplit(base_url.strip())
        same = not fallback_base_url or (fall.scheme, fall.hostname, fall.port) == (prim.scheme, prim.hostname, prim.port)
        return fallback_base_url or base_url, api_key if same else ""
    return base_url, api_key


# A trailing version segment (/v1, /api/paas/v4, /api/v3), or Gemini's
# /v1beta/openai. A bare /openai is Groq's root, which still needs /v1.
_VERSION_ROOT_RE = re.compile(r"/v\d+$|/v\d+[a-z]*\d*/openai$")


def _is_version_root(path: str) -> bool:
    """Does `path` already end at the API's version root?"""
    return bool(_VERSION_ROOT_RE.search(path.lower()))


def _split_base(base: str) -> tuple[SplitResult, str]:
    parts = urlsplit(base.strip().rstrip("/"))
    return parts, parts.path.rstrip("/")


def chat_completions_url(base: str) -> str:
    """The chat endpoint of a provider root, a version base or a complete chat URL: a base ending in a version segment
    (or Gemini's /v1beta/openai) gets /chat/completions, a root /v1/chat/completions. The ChatGPT plan's is its own."""
    if chatgpt.serves(base):
        return chatgpt.URL
    parts, path = _split_base(base)
    if not path.endswith("/chat/completions"):
        path += "/chat/completions" if _is_version_root(path) else "/v1/chat/completions"
    return urlunsplit((parts.scheme, parts.netloc, path, parts.query, ""))


def embeddings_url(base: str) -> str:
    """/embeddings beside a root, a version base (/v1, /api/paas/v4,
    /v1beta/openai) or a complete /chat/completions endpoint, or a complete
    /embeddings one."""
    parts, path = _split_base(base)
    if path.endswith("/chat/completions"):
        path = path[:-len("/chat/completions")] + "/embeddings"
    elif not path.endswith("/embeddings"):
        path += "/embeddings" if _is_version_root(path) else "/v1/embeddings"
    return urlunsplit((parts.scheme, parts.netloc, path, parts.query, ""))


def embedding_endpoint(*, base_url: str, api_key: str, embedding_base_url: str,
                       embedding_api_key: str) -> tuple[str, str]:
    """(embeddings URL, API key). Blank EMBEDDING_BASE_URL means the primary's
    endpoint and key; a URL of its own is never sent the primary's key."""
    if embedding_base_url:
        return embeddings_url(embedding_base_url), embedding_api_key
    return embeddings_url(base_url), embedding_api_key or api_key


# Words that show a 400 is about a field being unsupported rather than about
# its value ("temperature: unknown value" is about the value).
_REFUSAL_RE = re.compile(
    r"unsupported|not supported|does not support|unrecogni[sz]ed"
    r"|unknown (?:parameter|field|name|argument|key|property)"
    r"|extra (?:inputs?|fields?|properties)|extra_forbidden|not permitted"
    r"|cannot find field|only the default|max_completion_tokens")


def _refuses_field(text: str, field: str) -> bool:
    """Does `text` refuse `field` as a parameter? The name must stand alone (not
    inside a model id such as kimi-k2-thinking) next to a refusal word."""
    for m in re.finditer(rf"(?<![\w\-/]){field}(?![\w\-/])", text):
        if _REFUSAL_RE.search(text[max(0, m.start() - 80):m.end() + 80]):
            return True
    return False


# Said in place of pictures an endpoint would not take, of pictures it could not take as they were, and of older ones left
# out where it takes only so many.
PICTURES_REFUSED_NOTE = (
    "(Correction: the picture in this message was not shown to you after all, as this "
    "model takes no pictures. Say plainly that you can't see it; never guess what it shows.)")
PICTURE_FAILED_NOTE = (
    "(Correction: the picture in this message was not shown to you after all: the model's service refused it as it is, "
    "for its size, its format or what it could read of it. Say plainly that you could not open it; never guess what it "
    "shows.)")
PICTURE_OLDER_NOTE = (
    "(The picture in this message is no longer shown to you: the model's service takes only so many in one request. Look "
    "again if you still need it.)")
# A refusal that speaks of pictures, one that says the model takes none, one of the picture sent (Claude's "image exceeds
# 5 MB maximum", OpenAI's "Please make sure your image is valid", DashScope's "The image length and width do not meet the
# model restrictions"), and one of how many there are (vLLM's "At most 1 image(s) may be provided in one request"). Only
# the second is learned: a picture too large once is no model without eyes.
_OF_PICTURES = re.compile(r"image|vision|visual|multi-?modal")
_NO_EYES = re.compile(r"(?:does not|doesn't|do not|not) support|not supported|unsupported|unknown variant"
                      r"|only supported by|not (?:a |an )?(?:multi|vision)|not enabled|not available|text[- ]only"
                      r"|no endpoints? found|takes? no|cannot (?:read|see)|at most 0")
_OF_THIS_PICTURE = re.compile(r"\bsizes?\b|dimension|pixel|length and width|format|mime|media.?type|valid image"
                              r"|image is valid|exceed|too (?:large|big|small|many)|process|decod")
_TOO_MANY = re.compile(r"(?:too many|at most \d+|up to \d+|maximum (?:of )?\d+|number of) (?:images?|pictures?)\b")
# A request past the window that counts its pictures is refused for its length.
_OF_LENGTH = re.compile(r"context[ _](?:length|window)|prompt is too long")
# What `adapt_rejected_payload` says of a picture refused as it is, which says nothing of the model.
PICTURE = "picture"


def _pictures(message: dict) -> set[int]:
    """The pictures of a message, each by the hash of the address it is carried in."""
    content = message.get("content")
    return ({hash(p["image_url"]["url"]) for p in content if p["type"] == "image_url"} if isinstance(content, list)
            else set())


def refused_pictures(payload: dict, error_text: str) -> dict[int, str]:
    """The pictures a refusal is of (`PICTURE`), each with what the model is told in its place: those of the last message
    with any, as the requests before it were taken with the others; the others, where they are too many."""
    sent = [shown for m in payload.get("messages") or [] if (shown := _pictures(m))]
    older = set().union(*sent[:-1]) - sent[-1]
    if older and _TOO_MANY.search(error_text.lower()):
        return dict.fromkeys(older, PICTURE_OLDER_NOTE)
    return dict.fromkeys(sent[-1], PICTURE_FAILED_NOTE)


def leave_out(payload: dict, notes: dict[int, str]) -> None:
    """The pictures of a request that `notes` holds (`refused_pictures`) dropped, with their note after their message's
    words."""
    def without(message: dict) -> dict:
        gone = _pictures(message) & notes.keys()
        if not gone:
            return message
        left = [p for p in message["content"] if p["type"] == "text" or hash(p["image_url"]["url"]) not in gone]
        note = "\n".join(sorted({notes[one] for one in gone}))
        if any(p["type"] != "text" for p in left):
            return {**message, "content": [*left, {"type": "text", "text": note}]}
        return {**message, "content": "\n".join(p["text"] for p in left) + f"\n\n{note}"}
    payload["messages"] = list(map(without, payload["messages"]))


def without_pictures(payload: dict) -> bool:
    """Each message's image parts dropped, its words sent as plain text with
    PICTURES_REFUSED_NOTE; whether there were any."""
    messages = payload.get("messages") or []
    shown = [m for m in messages if isinstance(m.get("content"), list)]
    if not shown:
        return False
    payload["messages"] = [
        {**m, "content": "\n".join(p["text"] for p in m["content"] if p["type"] == "text")
         + f"\n\n{PICTURES_REFUSED_NOTE}"} if isinstance(m.get("content"), list) else m
        for m in messages]
    return True


def adapt_rejected_payload(payload: dict, error_text: str) -> str:
    """Rewrite `payload` for the field a 400 refused (the field itself, not its value or the model's name); return its
    name, or "". `thinking` and `temperature` drop, `max_tokens` becomes `max_completion_tokens`. PICTURE changes
    nothing: which pictures were refused is `refused_pictures`'s to say."""
    text = (error_text or "").lower()
    model = str(payload.get("model") or "").lower()
    if model:
        text = re.sub(rf"(?<!\w){re.escape(model)}(?!\w)", " ", text)
    # Or an upstream whose lowest effort is above none ("reasoning_effort none is not supported").
    if dialects.reasoning_off(payload.get("reasoning")) and (
            "reasoning is mandatory" in text or re.search(r"effort[\"' ]{0,3}none[^.\n]{0,40}not supported", text)):
        payload["reasoning"] = {"effort": "minimal"}
        return "reasoning"
    # Or a gateway that has no such field.
    if dialects.reasoning_off(payload.get("reasoning")) and _refuses_field(text, "reasoning"):
        payload.pop("reasoning")
        return "reasoning_switch"
    # Or a router with no upstream for the request: with tools it asks for upstreams that take every parameter
    # (dialects._router), and a model that does not reason has none taking `reasoning`, the off switch included
    # (OpenRouter's 404 "No endpoints found ..."). The switch is what such a model does not need. Found for none by the
    # account's data policy, it is no field's fault.
    if (dialects.reasoning_off(payload.get("reasoning")) and payload.get("tools") and "no endpoints found" in text
            and "data policy" not in text):
        payload.pop("reasoning")
        return "reasoning_switch"
    if "thinking" in payload and _refuses_field(text, "thinking"):
        payload.pop("thinking")
        return "thinking"
    if "max_tokens" in payload and _refuses_field(text, "max_tokens"):
        payload["max_completion_tokens"] = payload.pop("max_tokens")
        return "max_tokens"
    # Or a model that runs at one fixed temperature (Kimi K3, Claude 4.7 and later).
    if "temperature" in payload and (_refuses_field(text, "temperature") or re.search(
            r"temperature.{0,60}(?:\bonly\b|is fixed|fixed (?:at|to)|deprecated)|\bonly\b.{0,30}temperature", text)):
        payload.pop("temperature")
        return "temperature"
    # Qwen's switch, refused by a model that always thinks or by a host that has no such field.
    if "enable_thinking" in payload and "enable_thinking" in text:
        payload.pop("enable_thinking")
        return "enable_thinking"
    if "parallel_tool_calls" in payload and "parallel_tool_calls" in text:
        payload.pop("parallel_tool_calls")
        return "parallel_tool_calls"
    # A model whose lowest effort is above "none" steps up to "low"; one that takes no effort at all drops it.
    if "reasoning_effort" in payload and "reasoning_effort" in text:
        if payload["reasoning_effort"] == "none":
            payload["reasoning_effort"] = "low"
            return "reasoning_effort_none"
        payload.pop("reasoning_effort")
        return "reasoning_effort"
    # Pictures refused: by a model that takes none ("unknown variant `image_url`", "not a multimodal model"), or these.
    if _OF_PICTURES.search(text) and not _OF_LENGTH.search(text):
        if _NO_EYES.search(text) and not _OF_THIS_PICTURE.search(text):
            if without_pictures(payload):
                return "images"
        elif any(map(_pictures, payload.get("messages") or [])):
            return PICTURE
    # JSON mode refused, or no host behind a router takes it (OpenRouter's 404 "no endpoints
    # found ... filter by parameters"): the prompts ask for the JSON in words too.
    # Claude's compatible endpoint takes only json_schema and 400s json_object ("response_format.type:
    # Input should be 'json_schema'"); LM Studio likewise. Any 400 naming the field is about it.
    if "response_format" in payload and (_refuses_field(text, "response_format") or re.search(
            r"json_object|response_format", text) or (
            re.search(r"no endpoints? found", text) and "parameter" in text)):
        payload.pop("response_format")
        return "response_format"
    return ""


# What went wrong with a call, told apart by its status and the provider's own
# words. The spellings are the ones each vendor's documentation shows; the Chinese phrases are
# vendors' own error bodies (machine output, matched as sent). insufficient_quota: developers.openai.com/api/docs/guides/error-codes
# [own choice: no link for the other phrases, none could be confirmed].
_PROBLEM_WORDS = (
    # The ChatGPT plan's codes (developers.openai.com/siwc/token-sharing-open-source/errors-and-recovery, read 2026-12-24),
    # and chatgpt.SIGNED_OUT.
    ("plan_limit", r"subscription_sharing_\w*usage_limit_exceeded"),
    ("plan_off", r"subscription_sharing_user_not_eligible|subscription_sharing_route_not_supported"
                 r"|chatpass_v2_scope_not_authorized|chatpass_v2_invalid_authorization_context"),
    ("signed_out", r"chatgpt_signed_out|subscription_sharing_invalid_user"),
    # Also in the words of SiliconFlow's 403 ("your account balance is insufficient"), xAI's ("doesn't have any credits") and
    # Model Studio's (AllocationQuota.FreeTierOnly, "The free tier of the model has been exhausted").
    ("no_balance", r"insufficient[ _](?:balance|quota|credits?|funds)|exceeded (?:your )?current[ _]quota"
                   r"|balance is insufficient|n[o'\u2019]t have any credits|freetieronly|free tier[^.\n]{0,40}exhausted"
                   r"|exceeded_current_quota|credit balance is too low|arrear|good standing|account ?overdue"
                   r"|payment required|billing|prepay|欠费|余额不足|额度不足|资源包"),
    ("key", r"invalid[ _-]?(?:api[ _-]?key|authentication|token)|incorrect api key|api[ _]key[ _]invalid"
            r"|valid api key|api key not valid|authentication[ _](?:error|fails?)|invalid_iam_token|login fail|令牌已过期或验证不正确"),
    # OpenAI's 403 (unsupported_country_region_territory) and Gemini's 400 ("User location is not supported").
    ("region", r"(?:country|region|territory|location)[^.\n]{0,40}not (?:supported|available|allowed)"
               r"|unsupported_country|not (?:supported|available|allowed) in (?:your|this) (?:country|region|location)"),
    # A model the account has yet to turn on in the service's console: Ark's 404 ModelNotOpen ("has not activated the model"),
    # Model Studio's 403 AccessDenied.Unpurchased (help.aliyun.com/en/model-studio/error-code).
    ("inactive", r"modelnotopen|has not activated the model|accessdenied\.unpurchased|eligible for using the model"),
    # OpenRouter's 404 where the account's privacy settings leave the model no host: "No endpoints found matching your data
    # policy" (openrouter.ai/settings/privacy).
    ("privacy", r"matching your [^.\n]{0,40}data policy"),
    ("not_found", r"model[^.\n]{0,40}(?:not (?:found|exist)|does not exist|is not a valid|not available|unknown)"
                  r"|unknown model|model_not_found|no such model|invalid model|endpointormodel\.notfound|模型不存在"),
    ("context", r"context[ _](?:length|window)|maximum context|input token length too long|prompt is too long"
                r"|range of input length|tokens? exceeds?|exceeds? the (?:maximum|context)|request too large"),
    ("refused", r"content[ _]?filter|content[ _]policy|data_inspection_failed|inappropriate content"
                r"|considered high risk|content exists risk|requires moderation|sensitive ?content|不安全|敏感内容"),
)

# Gemini's 429 for a limit by the minute or the day opens as one for a spent account does ("You exceeded your current quota,
# please check your plan and billing details"), then names its page of limits (ai.google.dev/gemini-api/docs/rate-limits).
_LIMITS_PAGE = re.compile(r"/docs/rate-limits")

# One sentence for each, telling the person what to do.
PROBLEMS = {
    "no_balance": ("The account at this service has no balance or free quota left. Top it up in the "
                   "service's console, or choose another service."),
    "key": ("The service did not accept the key. Check that it was copied in full, that it belongs to this "
            "service and region (a China key does not work at an international address, nor the reverse), "
            "and that it is still valid."),
    "not_found": ("The service does not know this model name, or the account has no access to it. Copy the "
                  "exact name from the service's model list; some services require enabling the model in "
                  "their console first."),
    "inactive": ("The account has not activated this model. Activate it in the service's console, then try again."),
    "privacy": ("The account's privacy settings at the service exclude every host of this model. Allow it there, or "
                "choose another model."),
    "limited": ("The service is limiting requests right now. Wait a minute and try again, or check the rate "
                "limits of your plan."),
    "region": ("The service does not serve the region this computer's connection comes from. Use a connection it "
               "serves, or choose another service."),
    "context": ("The conversation is longer than this model can read at once. Choose a model with a longer "
                "context window; for a model on this computer, raise its context length."),
    "refused": ("The service's content review withheld this request or its answer. Rephrase the message, "
                "or choose another model."),
    "plan_limit": ("The usage limit of the ChatGPT plan, or the one set for this app in ChatGPT's settings, is reached. "
                   "Wait until it resets, or connect another service."),
    "plan_off": ("This ChatGPT account, workspace or region does not allow the plan to be used here. Sign in with "
                 "another account, or connect another service."),
    "signed_out": "The sign-in with ChatGPT has ended. Sign in again.",
}
# Those of the account behind the ChatGPT plan: neither another try nor the backup model is the answer.
PLAN_PROBLEMS = frozenset({"plan_limit", "plan_off", "signed_out"})

# Those that are of the model asked for, or of the account's right to it, and not of the service.
MODEL_PROBLEMS = frozenset({"not_found", "inactive", "privacy", "window_small"})


def model_problem(status, text: str) -> str:
    """A key of PROBLEMS for a failed call, or "" (an outage, or nothing known).
    The account's words come first: Kimi and Zhipu answer an empty balance with
    a 429, DashScope and Claude with a 400, Gemini a wrong key with a 400."""
    text = (text or "").lower()
    found = next((kind for kind, words in _PROBLEM_WORDS if re.search(words, text)), "")
    if found in PLAN_PROBLEMS:
        return found
    if status == 429 and _LIMITS_PAGE.search(text):
        return "limited"
    if status == 402 or found == "no_balance":
        return "no_balance"
    if status in (401, 403):
        # A 403 is the key's only where it says nothing else: OpenRouter answers a flagged message with one, OpenAI a
        # region it does not serve and a model the project has no access to.
        return found if status == 403 and found in ("refused", "region", *MODEL_PROBLEMS) else "key"
    if status == 429:
        # OpenAI's to a request above the account's allowance for a minute: waiting never lets it through.
        return "context" if "request too large" in text else "limited"
    if status == 404:
        return found if found in MODEL_PROBLEMS else "not_found"
    if status == 413:
        return "context"
    if status in (400, 422) or status is None:
        return found
    return ""
