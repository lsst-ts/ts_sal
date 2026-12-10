"""maven step (owner: Java port)."""

from __future__ import annotations

from .config import Config
from .model import Interface
from .sysdict import SystemDictionary

__all__ = ["run_maven"]


def run_maven(config: Config, sysdict: SystemDictionary, iface: Interface) -> None:
    raise NotImplementedError
