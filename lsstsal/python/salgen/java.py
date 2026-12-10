"""sal java step (owner: Java port)."""

from __future__ import annotations

from .config import Config
from .model import Interface
from .sysdict import SystemDictionary

__all__ = ["generate_sal_java"]


def generate_sal_java(config: Config, sysdict: SystemDictionary, iface: Interface) -> None:
    raise NotImplementedError
