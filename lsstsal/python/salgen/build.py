"""CMake project generation and ``lib`` step (owner: core/build)."""

from __future__ import annotations

from .config import Config
from .sysdict import SystemDictionary

__all__ = ["build_lib"]


def build_lib(config: Config, sysdict: SystemDictionary, subsys: str) -> None:
    raise NotImplementedError
