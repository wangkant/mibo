"""The tab the browser shows after OpenRouter sends it back (panels/signin.page): its words from the locales in the
page's language, any of the ten, tagged with that language's BCP 47 tag; a failure in the setup form's own words."""
from __future__ import annotations

import html

import pytest

from mibo.panels import signin
from mibo.text import i18n
from mibo.text.chatlangs import CODES


def _said(key: str, code: str) -> str:
    return html.escape(i18n.t(key, code))


@pytest.mark.parametrize("code", CODES)
def test_the_tab_speaks_the_page_s_language_under_its_own_tag(code: str) -> None:
    done = signin.page(code, "")
    assert f'<html lang="{"zh-CN" if code == "zh" else code}">' in done
    assert f"<h1>{_said('signin.page.titleOk', code)}</h1>" in done and _said("signin.page.ok", code) in done
    failed = signin.page(code, "signin_timeout")
    assert f"<h1>{_said('signin.page.titleFailed', code)}</h1>" in failed
    assert _said("setup_model.errors.signin_timeout", code) in failed and _said("signin.page.close", code) in failed


@pytest.mark.parametrize("error", sorted(signin.PAGE_ERRORS))
def test_a_failure_is_named_as_the_setup_form_names_it(error: str) -> None:
    told = signin.page("fr", error)
    assert _said(f"setup_model.errors.{error}", "fr") in told
    # A link that finished nothing changed nothing in Mibo either: nothing there to go back to.
    assert (_said("signin.page.close", "fr") in told) == (
        error not in ("signin_link_invalid", "signin_denied", "signin_chatgpt_denied"))


def test_any_other_failure_is_the_key_s_check() -> None:
    for error in ("signin_key_rejected", "model_unreachable", "generic"):
        assert _said("signin.page.verify", "ja") in signin.page("ja", error)


def test_the_tab_of_a_sign_in_with_chatgpt_names_it() -> None:
    done, failed = signin.page("es", "", "chatgpt"), signin.page("es", "model_unreachable", "chatgpt")
    assert _said("signin.page.titlePlan", "es") in done and _said("signin.page.okPlan", "es") in done
    assert _said("signin.page.verifyPlan", "es") in failed


def test_a_spelling_of_a_language_is_read_as_its_code() -> None:
    assert '<html lang="zh-TW">' in signin.page("zh_TW", "") and '<html lang="pt-BR">' in signin.page("pt", "")
