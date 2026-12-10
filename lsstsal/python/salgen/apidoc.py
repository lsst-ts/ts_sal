"""apidoc step (owner: packaging/docs port)."""

from __future__ import annotations

from .config import Config
from .sysdict import SystemDictionary

__all__ = ["run_apidoc"]


def run_apidoc(config: Config, sysdict: SystemDictionary, subsystems: list[str], upload: bool = False) -> None:
    raise NotImplementedError
