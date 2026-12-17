"""Closed catalog. An employee cannot specify a binary, model or endpoint."""

from dataclasses import dataclass
from typing import Literal

RuntimeName = Literal["fake-v1", "fixture-v1", "codex-offline-v1"]
CODEX = "codex-offline-v1"
TOKENS = 160


@dataclass(frozen=True)
class Runtime:
    isolated: bool
    synthetic_inference: bool = False


RUNTIMES = {
    "fake-v1": Runtime(False),
    "fixture-v1": Runtime(True),
    CODEX: Runtime(True, True),
}
