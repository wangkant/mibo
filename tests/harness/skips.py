"""Skips the suite lets stand where it otherwise requires a test to run."""
from __future__ import annotations

# How a skip for want of a renderer starts. It is the one skip of a browser test that MIBO_REQUIRE_BROWSER lets
# stand (conftest.py): a runner with no GPU draws too slowly, as some people's machines do, and what the app does
# there is the fallback's tests, which run everywhere.
CANNOT_DRAW = "this machine cannot draw a 3D model in time"
