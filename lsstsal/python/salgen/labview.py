"""labview step (owner: packaging/docs port)."""

from __future__ import annotations

from .config import Config
from .model import Interface
from .sysdict import SystemDictionary

__all__ = ["generate_labview"]


def generate_labview(config: Config, sysdict: SystemDictionary, iface: Interface) -> None:
    raise NotImplementedError
