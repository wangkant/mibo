"""What a thing is about: the subjects the feed files things under.

A fixed taxonomy, as the IAB Content Taxonomy and Google's content categories are: each subject with the
offered topic it sits under and its name in English and Chinese. The fifteen topics offered on the first run
are among them; a finer subject names the offered topic it sits under, so "Science" picked on the first run
covers astronomy, physics and biology, and the taste model then learns which of those the person opens.

Which subjects a thing is about, and which a person's own word stands for, is the model's judgement: one
batched call after each sources round labels both (labels.py). What each catalogue source brings is data
(sources/subjects.json). Nothing here reads a thing's words.
"""
from __future__ import annotations

import re

# key: (the offered topic it sits under or "", (English name, Chinese name))
SUBJECTS = {
    "tech": ("", ("Tech", "科技")),
    "gadgets": ("tech", ("Gadgets", "数码")),
    "internet": ("tech", ("Internet", "互联网")),
    "security": ("tech", ("Security", "网络安全")),
    "ai": ("", ("AI", "AI")),
    "programming": ("", ("Programming", "编程")),
    "science": ("", ("Science", "科学")),
    "space": ("science", ("Space", "天文航天")),
    "physics": ("science", ("Physics, chemistry, maths", "物理化学数学")),
    "biology": ("science", ("Biology and medicine", "生物医学")),
    "health": ("", ("Health", "健康")),
    "fitness": ("sports", ("Fitness", "健身")),
    "games": ("", ("Games", "游戏")),
    "anime": ("", ("Anime", "动画")),
    "music": ("", ("Music", "音乐")),
    "film": ("", ("Film", "电影")),
    "books": ("", ("Books", "读书")),
    "history": ("", ("History", "历史")),
    "philosophy": ("", ("Ideas", "思想")),
    "design": ("", ("Design", "设计")),
    "art": ("design", ("Art", "艺术")),
    "architecture": ("design", ("Architecture", "建筑")),
    "photography": ("design", ("Photography", "摄影")),
    "fashion": ("", ("Fashion", "时尚")),
    "food": ("", ("Food", "美食")),
    "travel": ("", ("Travel", "旅行")),
    "outdoors": ("travel", ("Outdoors", "户外")),
    "finance": ("", ("Finance", "财经")),
    "crypto": ("finance", ("Crypto", "加密货币")),
    "economy": ("finance", ("Economy", "经济")),
    "business": ("finance", ("Business", "商业")),
    "career": ("", ("Work", "职场")),
    "politics": ("", ("Politics and world news", "时政")),
    "military": ("", ("Military", "军事")),
    "society": ("", ("Society", "社会")),
    "relationships": ("", ("Relationships", "情感")),
    "law": ("", ("Law and crime", "法律案件")),
    "environment": ("", ("Climate and environment", "环境气候")),
    "nature": ("", ("Animals and nature", "动物自然")),
    "pets": ("", ("Pets", "宠物")),
    "sports": ("", ("Sports", "运动")),
    "cars": ("", ("Cars", "汽车")),
    "education": ("", ("Education", "教育")),
    "parenting": ("", ("Parenting", "育儿")),
    "humor": ("", ("Humor", "幽默")),
    "celebrity": ("", ("Celebrities", "明星八卦")),
    "diy": ("", ("Home and making", "家居手作")),
}

# The fifteen offered on the first run, in the order the page shows them.
OFFERED = ("tech", "ai", "games", "anime", "music", "film", "science", "finance", "design", "food", "sports",
           "history", "programming", "travel", "books")
# At most this many subjects per thing or per word, the main one first.
MOST = 3

# A subject by its key or either of its names, as a person picks or types it.
_NAMED = {name.casefold(): key for key, (_, names) in SUBJECTS.items() for name in (key, *names)}


def under(key: str) -> list[str]:
    """A subject and the finer ones under it."""
    return [key] + [k for k, row in SUBJECTS.items() if row[0] == key]


def name(key: str, lang: str) -> str:
    names = SUBJECTS[key][1]
    return names[1] if str(lang).split("-")[0].lower() == "zh" else names[0]


def listing() -> str:
    """The subjects as a prompt lists them: one line each, its key and names."""
    return "\n".join(f"- {key}: {en} / {zh}" for key, (_, (en, zh)) in SUBJECTS.items())


def clean(raw) -> list[str]:
    """The subject keys of a model's answer, each once, MOST at most; anything else left out."""
    if not isinstance(raw, list):
        return []
    return list(dict.fromkeys(k for k in (str(x).strip().casefold() for x in raw) if k in SUBJECTS))[:MOST]


def plain(word) -> str:
    """A person's word as it is compared: casefolded, spaces made single."""
    return " ".join(str(word or "").casefold().split())


def catalogued(word) -> str:
    """The subject a word is the key or a name of ("science", "Science"), or ""."""
    return _NAMED.get(plain(word), "")


def groups(word, said: dict) -> tuple:
    """The subjects a person's word stands for, one group for each, each group a subject with the finer ones
    under it: a subject's key or name is that one; any other word, those the model said it is about (`said`:
    plain word -> keys, profile.said_subjects); a word it has not read yet stands for none."""
    key = catalogued(word)
    keys = [key] if key else said.get(plain(word), ())
    return tuple(tuple(under(k)) for k in keys if k in SUBJECTS)


def stands_for(word, said: dict) -> tuple:
    """Every subject a person's word stands for."""
    return tuple(dict.fromkeys(k for group in groups(word, said) for k in group))


def says(word, text: str) -> bool:
    """Whether `text` holds the person's word as they wrote it, as muted words are matched: a run of letters
    whole, a run of Han, kana or Hangul anywhere (they are written without spaces)."""
    parts = plain(word).split()
    if not parts:
        return False
    pattern = r"\s*".join(map(re.escape, parts))
    if parts[0][0].isalnum() and parts[0][0].isascii():
        pattern = r"(?<![^\W_])" + pattern
    if parts[-1][-1].isalnum() and parts[-1][-1].isascii():
        pattern += r"(?![^\W_])"
    return re.search(pattern, plain(text)) is not None


def bears(word, on: set, text: str, said: dict) -> bool:
    """Whether a thing on the subjects `on`, whose words are `text`, is on a person's word, taken as one
    interest: a subject's own name when the thing is on that subject; any other word when the thing says it, or
    is on every subject the word stands for ("AI art" needs AI and art)."""
    found = groups(word, said)
    on_all = bool(found) and all(set(group) & on for group in found)
    return on_all if catalogued(word) else on_all or says(word, text)
