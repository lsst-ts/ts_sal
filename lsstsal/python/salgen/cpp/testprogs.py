"""C++ test/sample program generation (owner: C++ test program port)."""

from __future__ import annotations

from ..config import Config
from ..cpptypes import CppProgram, Fragments
from ..model import Interface
from ..sysdict import SystemDictionary

__all__ = ["generate_test_programs"]


def generate_test_programs(
    config: Config, sysdict: SystemDictionary, iface: Interface, fragments: Fragments
) -> list[CppProgram]:
    """Write the test/sample program sources; return what CMake must build."""
    raise NotImplementedError
