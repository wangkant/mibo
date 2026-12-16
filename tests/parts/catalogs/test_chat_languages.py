"""The chat languages (mibo/text/chatlangs.py): the ten the interface is written in, each with its locale, and the line a
failed model call answers with, in the chat's language (locales, chat.modelFailed). What they write is read by the
model in any language; no language's words are matched in code."""
from __future__ import annotations

from pathlib import Path

import pytest

from mibo.config.settings import AgentSettings
from mibo.engine.agent import Agent
from mibo.home import PACKAGE_DIR
from mibo.model import turns
from mibo.text import chatlangs, i18n


def test_every_chat_language_has_its_locale() -> None:
    assert len(set(chatlangs.CODES)) == 10
    assert all((PACKAGE_DIR / "locales" / f"{code}.json").is_file() for code in chatlangs.CODES)


@pytest.mark.parametrize("code", chatlangs.CODES)
def test_a_failed_model_call_answers_in_the_chats_language(tmp_path: Path, code: str) -> None:
    character = Agent(AgentSettings(api_key="test-key", persona_name="Nova", lang="en", persona="A friend.",
                                    memory_file=str(tmp_path / "memory.json")))
    character.chat_lang = code
    line = turns.failure_excuse(character.chat_lang)
    assert line == i18n.t("chat.modelFailed", code) and line != "chat.modelFailed"
    # The settings keep a language outside the ten, with a warning; its failure line is English.
    character.chat_lang = "it"
    assert turns.failure_excuse(character.chat_lang) == i18n.t("chat.modelFailed", "en")
