"""rpm step (owner: packaging/docs port)."""

from __future__ import annotations

from .config import Config
from .model import Interface
from .sysdict import SystemDictionary

__all__ = ["run_rpm"]


def run_rpm(config: Config, sysdict: SystemDictionary, iface: Interface) -> None:
    raise NotImplementedError
