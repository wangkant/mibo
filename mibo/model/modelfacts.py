"""Everything the app knows of one model at one service, read together: what the service refused or took beats what the
check measured, which beats what is documented (catalogue, model profile, host rules), which beats the default. It
only reads; each source keeps its own file. Precedence is per property: thinking_switch skips the measured tier.
"""
from __future__ import annotations

from functools import cached_property
from pathlib import Path

from mibo.model import abilities, dialects, modelcatalog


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

    @property
    def off_honoured(self) -> bool | None:
        return ((self.measured or {}).get("thinking_detail") or {}).get("off")

    def refused(self, field: str) -> bool:
        key = (field, self.url, self.model)
        # `thinking` is remembered as an answer either way; False is the refusal.
        return self._seen.get(key) is False if field == "thinking" else key in self._seen

    def fixed_temperature(self) -> bool:
        return self.refused("temperature") or modelcatalog.fixed_temperature(self.url, self.model)

    def reasons(self) -> bool:
        return (self.record or {}).get("thinking") == "yes" or dialects.always_thinks(self.model, self.url)

    def thinking_switch(self, default=None):
        verdict = self._seen.get(("thinking", self.url, self.model))
        if verdict is not None:
            return verdict
        if self.line is not None:
            return modelcatalog.toggles(self.line)
        return default

    def lowest_effort(self) -> str:
        return modelcatalog.lowest_effort(self.line)
