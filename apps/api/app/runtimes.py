"""Closed catalog. An employee cannot specify a binary, model or endpoint."""

from dataclasses import dataclass
from typing import Literal

RuntimeName = Literal[
    "fake-v1",
    "fixture-v1",
    "codex-offline-v1",
    "local-coder",
    "local-plan",
    "local-project",
]
LOCAL = ("local-coder", "local-plan", "local-project")
# Only the native picker / preview / confirm flow may admit these runtimes.
INSPECTIONS = ("inspect-codex", "inspect-claude")
REVIEWABLE = LOCAL + INSPECTIONS
CODEX = "codex-offline-v1"
TOKENS = 160


@dataclass(frozen=True)
class Runtime:
    isolated: bool
    synthetic_inference: bool = False


RUNTIMES = {
    "fake-v1": Runtime(False),
    "fixture-v1": Runtime(True),
    "local-coder": Runtime(True),
    "local-project": Runtime(True),
    "local-plan": Runtime(True),
    CODEX: Runtime(True, True),
}
