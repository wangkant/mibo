"""A character made straight from its settings, without the page, and the character behind a running app."""
from __future__ import annotations

from pathlib import Path

from mibo.config.settings import AgentSettings
from mibo.engine.agent import Agent


def character(folder: Path, lang: str = "zh", **settings) -> Agent:
    """A real Agent whose memory file lies in `folder`; `settings` are AgentSettings fields over these."""
    values = {"api_key": "test-key", "persona_name": "小夏" if lang == "zh" else "Luna", "persona": "A friend.",
              "memory_file": str(Path(folder) / "memory.json"), **settings}
    return Agent(AgentSettings(lang=lang, **values))


def agent_of(app) -> Agent:
    """The Agent the app's character runs on."""
    return app.workspace.character.agent
