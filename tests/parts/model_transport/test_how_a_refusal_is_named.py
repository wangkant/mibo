"""What kept a service from serving a request is told apart by its status and its own words (endpoints.model_problem), and
the test before a save names it by the same table (setupform.probe_error). Each body is as the service words it."""
from __future__ import annotations

import json

import pytest

from mibo.config import setup_wizard as sw
from mibo.config import setupform
from mibo.model import chatgpt, dialects
from mibo.model.endpoints import adapt_rejected_payload, model_problem

REFUSALS = {
    "OpenAI, a region": (403, "region", {"error": {"code": "unsupported_country_region_territory",
                                                   "message": "Country, region, or territory not supported"}}),
    "Gemini, a region": (400, "region", {"error": {"code": 400, "message": "User location is not supported for the API use.",
                                                   "status": "FAILED_PRECONDITION"}}),
    "SiliconFlow, no balance": (403, "no_balance", {"code": 30001, "message": "Sorry, your account balance is insufficient"}),
    "Model Studio, the free tier": (403, "no_balance", {"error": {
        "message": "The free tier of the model has been exhausted. If you wish to continue access the model on a paid basis, "
                   "please disable the \"use free tier only\" mode in the management console.",
        "type": "AllocationQuota.FreeTierOnly"}}),
    "xAI, no credits": (403, "no_balance", {
        "code": "The caller does not have permission to execute the specified operation",
        "error": "Your newly created team doesn't have any credits or licenses yet."}),
    "Ark, a model to activate": (404, "inactive", {"error": {
        "code": "ModelNotOpen", "message": "Your account 2100000000 has not activated the model doubao-seed-2-1-lite. "
                                           "Please activate the model service in the Ark Console.", "type": "NotFound"}}),
    "Model Studio, not activated": (403, "inactive", {"error": {
        "code": "AccessDenied.Unpurchased", "message": "Access to model denied. Please make sure you are eligible for using the model."}}),
    "OpenRouter, the data policy": (404, "privacy", {"error": {
        "message": "No endpoints found matching your data policy (Free model publication). Configure: "
                   "https://openrouter.ai/settings/privacy", "code": 404}}),
    # As before.
    "a wrong key": (403, "key", {"error": {"message": "Invalid token"}}),
    "a model there is not": (404, "not_found", {"error": {"message": "No endpoints found for some/model."}}),
}


@pytest.mark.parametrize("status, kind, body", list(REFUSALS.values()), ids=list(REFUSALS))
def test_a_refusal_is_named_by_what_the_service_says(status, kind, body):
    text = json.dumps(body, ensure_ascii=False)
    assert model_problem(status, text) == kind
    # The test before a save keeps the first of its words alone (setup_wizard._post).
    assert setupform.probe_error(sw.Probe("u", status, text[:240])) == setupform.PROBLEMS[kind]


@pytest.mark.parametrize("probe, code", [
    (sw.Probe("u", 503, "<html>upstream</html>"), "model_down"), (sw.Probe("u", 0, sw.LATE), "model_timeout"),
    (sw.Probe("u", 0, "All connection attempts failed"), "model_unreachable"), (sw.Probe("u", 405, ""), "model_unreachable"),
    # The ChatGPT plan's address is not the person's to mend.
    (sw.Probe(chatgpt.URL, 503, ""), "model_down"), (sw.Probe(chatgpt.URL, 0, sw.LATE), "model_timeout"),
    (sw.Probe(chatgpt.URL, 0, "Connection error."), "signin_chatgpt_unreachable"), (sw.Probe(chatgpt.URL, 405, ""), "model_rejected")])
def test_an_answer_that_names_nothing_is_told_from_none(probe, code):
    assert setupform.probe_error(probe) == code


def test_the_accounts_data_policy_teaches_nothing_of_the_models_fields():
    payload = {"model": "a/b", "tools": [{}], "reasoning": dialects.GATEWAY_OFF}
    assert adapt_rejected_payload(dict(payload), "No endpoints found that support the requested parameters") == "reasoning_switch"
    assert adapt_rejected_payload(dict(payload), "No endpoints found matching your data policy") == ""
