"""What a model needs on the wire beyond its host's rules, from mibo/data/modelprofiles.json: the default, then the
longest prefix row, then the exact row, then the same for `host`'s rows; a model no row matches gets the default."""
from __future__ import annotations

import functools
import json
import logging
from pathlib import Path

from mibo.home import PACKAGE_DIR
from mibo.model.modelcatalog import fits

logger = logging.getLogger("agent")
PATH = PACKAGE_DIR / "data" / "modelprofiles.json"


@functools.cache
def _load(path: Path) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    # One row for each id a row holds for.
    return {**data, "rows": [{**row, "match": one} for row in data["rows"] for one in row["match"]]}


def _layers(rows: list[dict], model: str) -> list[dict]:
    hits = [row for row in rows if fits(row["match"], model)]
    prefix = max((r for r in hits if r["match"].endswith("*")), key=lambda r: len(r["match"]), default=None)
    exact = next((r for r in hits if not r["match"].endswith("*")), None)
    return [r for r in (prefix, exact) if r is not None]


@functools.cache
def profile(model: str, host: str = "") -> dict:
    data = _load(PATH)
    rows = data["rows"]
    layers = _layers([r for r in rows if "host" not in r], model)
    # A prefixed name at a host is another maker's model passed through, not the host's own deployment.
    if host and "/" not in model:
        layers += _layers([r for r in rows if r.get("host") == host], model)
    if not layers:
        logger.info("[Agent] no model profile for %s; the default holds", model)
    merged = dict(data["default"])
    for row in layers:
        merged.update({k: v for k, v in row.items() if k in data["default"]})
    return merged
