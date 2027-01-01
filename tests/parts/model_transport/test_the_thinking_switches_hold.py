"""The thinking switch on and off as sent to every host and model the catalogue and the tests name (llm.thinking_off,
abilities.thinking_on, the spellings the check tries, the probe's question), byte for byte as recorded in
tests/data/thinking_switches.json before the switches became data rows."""
from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from mibo.home import PACKAGE_DIR
from mibo.model import abilities, dialects, modelcatalog
from mibo.model.llm import thinking_off

RECORD = Path(__file__).resolve().parents[2] / "data" / "thinking_switches.json"
HOSTS = ("https://api.deepseek.com", "https://api.openai.com/v1", "https://api.anthropic.com/v1",
         "https://generativelanguage.googleapis.com/v1beta/openai", "https://dashscope.aliyuncs.com/compatible-mode/v1",
         "https://dashscope-intl.aliyuncs.com/compatible-mode/v1", "https://api.siliconflow.cn/v1",
         "https://api.siliconflow.com/v1", "https://openrouter.ai/api/v1", "https://api.moonshot.cn/v1",
         "https://api.moonshot.ai/v1", "https://open.bigmodel.cn/api/paas/v4", "https://api.z.ai/api/paas/v4",
         "https://api.minimax.io/v1", "https://api.minimax.cn/v1", "https://api.minimaxi.com/v1",
         "https://ark.cn-beijing.volces.com/api/v3", "https://qianfan.baidubce.com/v2", "https://baidubce.com/v2",
         "https://api.tencentmaas.com/v1", "https://tokenhub.tencentcloudmaas.com/v1", "https://gateway.example/v1",
         "http://127.0.0.1:4000/v1", "https://relay.example/v1", "https://api.groq.com/openai/v1",
         "https://api.x.ai/v1", "https://notdeepseek.com/v1")
NAMES = ("m", "acme-9", "any-name", "gpt-6-luna", "o3", "claude-sonnet-5-5", "claude-opus-5-5", "gemini-2.5-flash",
         "gemini-3.8-flash", "gemini-4-carbon", "qwen-plus", "qwen3.6-plus", "Qwen/Qwen3-32B", "z-ai/glm-5.2",
         "kimi-k3", "kimi/kimi-k3", "kimi-k3.1-pro", "kimi/kimi-k3.1-pro", "kimi-k2.6", "glm-4.7-flash", "MiniMax-M3",
         "MiniMax-M4", "doubao-seed-2-1-lite-260915", "deepseek-v4.1-flash", "deepseek/deepseek-v4.1-flash",
         "deepseek-reasoner", "google/gemini-3-pro", "ernie-5.0", "hunyuan-t2")


def _pairs() -> list[tuple[str, str]]:
    # The bundled catalogue, not the suite's stand-in.
    data = json.loads(Path(modelcatalog.__file__).with_name("modelcatalog.json").read_text(encoding="utf-8"))
    rows = json.loads((PACKAGE_DIR / "data" / "modelprofiles.json").read_text(encoding="utf-8"))["rows"]
    names = {*NAMES, *(one.replace("*", "x") for row in rows for one in row["match"])}
    listed = {(provider["api"], name) for provider in data["providers"].values() for name in provider["models"]}
    return sorted(listed | {(url, name) for url in HOSTS for name in names})


def _sent(payload: dict) -> str:
    # The model's own name stands as "*", so one recorded value serves every model sent alike.
    return json.dumps({**payload, "model": "*"})


def _row(url: str, model: str) -> list[str]:
    base = {"model": model, "messages": [], "temperature": 0.3}
    out = [_sent(thinking_off(dict(base), url, takes, lowest))
           for takes in (None, True, False) for lowest in ("", "minimal")]
    stale = {**base, "thinking": {"type": "disabled"}, "enable_thinking": False, "thinking_budget": 9,
             "reasoning": {"effort": "none"}, "reasoning_effort": "none"}
    # The levels the record was made with; a model's own default level is held in test_what_each_model_needs.py.
    for level in ("standard", "deep", "probe"):
        for param in abilities.PARAMS:
            payload = json.loads(json.dumps(stale))
            budget = abilities.thinking_on(payload, url, level, param)
            out.append(f"{budget} {_sent(payload)}")
    out.extend(" ".join(abilities._params_for(SimpleNamespace(thinking_verdict=lambda u, m, v=verdict: v), url, model))
               for verdict in (None, True, False))
    row = dialects.host(url)
    out.append(str(row is None or row.off is None))
    return out


def table() -> dict:
    """{"values": each distinct answer, "rows": each distinct row as indexes into values, "hosts": {url: {model: row}}}."""
    values: dict[str, int] = {}
    rows: dict[tuple, int] = {}
    hosts: dict[str, dict[str, int]] = {}
    for url, model in _pairs():
        picks = tuple(values.setdefault(v, len(values)) for v in _row(url, model))
        hosts.setdefault(url, {})[model] = rows.setdefault(picks, len(rows))
    return {"values": list(values), "rows": [list(r) for r in rows], "hosts": hosts}


def _read(t: dict) -> dict:
    return {(url, model): [t["values"][i] for i in t["rows"][n]]
            for url, models in t["hosts"].items() for model, n in models.items()}


def test_every_host_and_model_is_sent_the_switch_it_was_sent_before():
    recorded, now = _read(json.loads(RECORD.read_text(encoding="utf-8"))), _read(table())
    assert set(now) == set(recorded)
    for key, answers in recorded.items():
        assert now[key] == answers, key


def test_every_host_row_says_where_it_is_stated():
    for row in json.loads(dialects.PATH.read_text(encoding="utf-8"))["rows"]:
        assert row["source"].startswith("https://") and row["says"], row["name"]
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", row["checked"]), row["name"]


def test_a_row_with_a_field_the_table_does_not_have_is_refused(tmp_path):
    # A misspelt switch would otherwise pass for the generic rule and send a host what it never got.
    data = json.loads(dialects.PATH.read_text(encoding="utf-8"))
    data["rows"][0]["of"] = {"thinking": {"type": "disabled"}}
    wrong = tmp_path / "dialects.json"
    wrong.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(TypeError):
        dialects._rows(wrong)
