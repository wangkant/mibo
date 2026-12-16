"""The context gauge under each chat (context design, stage S5): the chat's last reply request by part, read back
against the turns the chat holds now."""
from __future__ import annotations

from mibo.model import context
from mibo.model.llm import ModelClient, purpose


class ContextGauge:
    """Each chat's last reply request: the prompt tokens the endpoint reported for it, the input limit and the
    estimated size of each part (system prompt, tools, turn context, checkpoint, the turns and the turn's tool rounds),
    with the turns it held."""

    def __init__(self, models: ModelClient):
        self.models = models
        self._turn_sizes: dict[str, float] = {}
        self._requests: dict[str, dict] = {}

    def turn_context(self, pkey: str, tokens: float) -> None:
        """The estimated size of the turn context the chat `pkey` is sending now."""
        self._turn_sizes[pkey] = tokens

    def note(self, pkey: str, model: str, rows: list[dict], sent: tuple) -> None:
        """The chat's reply request just answered by `model`, `sent` its (system prompt, tools), `rows` the turns the
        chat holds after it; nothing before the endpoint reported a size."""
        url = self.models.endpoint_for(model)[0]
        anchor = context.anchor(self.models, url, model)
        if anchor is None:
            return
        system, tools = sent
        held = rows[:-1] if rows and rows[-1].get("role") == "assistant" else rows
        summary = context.rows_tokens(held[:1]) if held and held[0].get("role") == context.CHECKPOINT else 0.0
        parts = {"system": context.estimate({"messages": [{"role": "system", "content": system}]}),
                 "tools": context.estimate({"tools": tools}) if tools else 0.0,
                 "memory": self._turn_sizes.get(pkey, 0.0), "summary": summary}
        parts["recent"] = max(0.0, anchor[1] - sum(parts.values()))
        with purpose("reply"):
            limit = self.models.budget(url, model, self.models.reply_effort(url, model)).limit
        self._requests[pkey] = {
            "prompt": anchor[0], "parts": parts, "limit": limit, "rows": rows,
            "held": context.rows_tokens(held), "summary": summary, "ratio": context.ratio(self.models, url, model),
            "sent": sent}

    def last(self, pkey: str) -> dict | None:
        """The chat's last request as noted; None before its first in this run."""
        return self._requests.get(pkey)

    def view(self, pkey: str, rows: list[dict]) -> dict | None:
        """The gauge over the turns `rows` the chat holds now: the last request's prompt tokens over the input limit
        (once a compaction or a clear changed the turns since, moved by what they changed and marked estimated) with
        its parts in tokens; None before the chat's first request in this run."""
        seen = self._requests.get(pkey)
        if not seen:
            return None
        parts, ratio, prompt = dict(seen["parts"]), seen["ratio"], seen["prompt"]
        estimated = rows is not seen["rows"]
        if estimated:
            # The turns changed under the gauge: the checkpoint and the turns as they are now.
            first = 1 if rows and rows[0].get("role") == context.CHECKPOINT else 0
            summary = context.rows_tokens(rows[:1]) if first else 0.0
            moved = context.rows_tokens(rows) - seen["held"]
            parts["recent"] = max(0.0, parts["recent"] + moved - (summary - seen["summary"]))
            parts["summary"] = summary
            prompt = max(0, round(prompt + ratio * moved))
        scale = prompt / max(1.0, sum(parts.values()))
        return {"known": True, "tokens": prompt, "limit": seen["limit"], "estimated": estimated,
                "percent": min(100, round(100 * prompt / seen["limit"])),
                "parts": {name: round(scale * value) for name, value in parts.items()}}
