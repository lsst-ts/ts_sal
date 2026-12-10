"""``sal cpp`` step: C++ SAL API generation (owner: C++ library port)."""

from __future__ import annotations

from ..config import Config
from ..cpptypes import CppProgram
from ..model import Interface
from ..sysdict import SystemDictionary

__all__ = ["generate_sal_cpp"]


def generate_sal_cpp(config: Config, sysdict: SystemDictionary, iface: Interface) -> list[CppProgram]:
    """Generate all C++ sources for *iface*; return the programs to build.

    Must call :func:`salgen.cpp.testprogs.generate_test_programs` with the
    fragments and include the programs it returns.
    """
    raise NotImplementedError
