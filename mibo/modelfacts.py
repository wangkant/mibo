"""Everything the app knows of one model at one service, read together.

Precedence: what the service itself refused or took (the caller's refusal memory, llm.py) beats what the app's
check measured (abilities.py), which beats what is documented (the models.dev catalogue, modelcatalog.py; the
model's needs, modelprofile.py; the host's switches, dialects.py), which beats the default. Each source keeps its
own file and update path; this only reads them together. The host's and the model's request needs are applied
on the call path itself (dialects.prepare) and are not repeated here.

    Facts(url, model, runtime=None, seen=None)
                            `url` the chat-completions URL; `runtime` the folder of the check's record;
                            `seen` the caller's refusal memory ((field, url, model) -> value)
        .line               the catalogue's line at this service, or None
        .measured           the check's own record, or None before a check
        .record             the abilities: measured over the catalogue's, or None for neither
        thinking_switch(default=None)
                            whether DeepSeek's `thinking` switch is taken: the service's answer, else the
                            catalogue's (a switch for a model with one), else `default`
        lowest_effort()     the effort that lowers a catalogued model with no switch, else ""
"""
from __future__ import annotations

from functools import cached_property
from pathlib import Path

from . import abilities, modelcatalog


class Facts:
    def __init__(self, url: str, model: str, runtime: Path | None = None, seen: dict | None = None) -> None:
        self.url, self.model, self.runtime = url, model, runtime
        self._seen = seen if seen is not None else {}

    @cached_property
    def line(self) -> dict | None:
        return modelcatalog.entry(self.url, self.model)

    @cached_property
    def measured(self) -> dict | None:
        return abilities.measured(self.runtime, self.url, self.model)

    @cached_property
    def record(self) -> dict | None:
        return abilities.record(self.runtime, self.url, self.model)

    def thinking_switch(self, default=None):
        verdict = self._seen.get(("thinking", self.url, self.model))
        if verdict is not None:
            return verdict
        if self.line is not None:
            return modelcatalog.toggles(self.line)
        return default

    def lowest_effort(self) -> str:
        return modelcatalog.lowest_effort(self.line)
