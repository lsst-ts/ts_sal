"""Types shared between the C++ code generators and the CMake build layer.

* :data:`Fragments` - per topic code snippets used to assemble SAL_<subsys>.cpp
  and the test programs (the TCL wrote them to ``include/SAL_<subsys>_<name><kind>.tmp``).
* :class:`CppProgram` - one executable the generated CMake project builds.
"""

from __future__ import annotations

import dataclasses
import re
from pathlib import Path

__all__ = ["Fragments", "FRAGMENT_KINDS", "CppProgram", "load_fragments_from_dir"]

# Fragment kinds, i.e. the suffix of the historic .tmp file names.
FRAGMENT_KINDS = (
    "Cget",
    "LCget",
    "Cput",
    "Cchk",
    "Csub",
    "Cpub",
    "Cargs",
    "Cout",
    "shmout",
    "shmin",
    "Pargs",
    "Ppub",
    "monout",
    "monin",
)

# Fragments[name][kind] -> exact text of the historic .tmp file. ``name`` is
# the topic name without the subsystem prefix, e.g. "command_setScalars",
# "logevent_heartbeat", "scalars".
Fragments = dict[str, dict[str, str]]


def load_fragments_from_dir(include_dir: Path, subsys: str) -> Fragments:
    """Read ``SAL_<subsys>_<name><kind>.tmp`` files (development/testing aid)."""
    kinds = sorted(FRAGMENT_KINDS, key=len, reverse=True)
    pattern = re.compile(rf"^SAL_{re.escape(subsys)}_(.+?)({'|'.join(kinds)})\.tmp$")
    frags: Fragments = {}
    for path in sorted(include_dir.glob(f"SAL_{subsys}_*.tmp")):
        m = pattern.match(path.name)
        if m:
            frags.setdefault(m.group(1), {})[m.group(2)] = path.read_text()
    return frags


@dataclasses.dataclass
class CppProgram:
    """An executable built from generated sources and linked to ``SAL_<subsys>``.

    Paths are relative to ``$SAL_WORK_DIR``. ``sources`` must NOT include
    ``SAL_<subsys>.cpp`` - programs link against the subsystem library instead
    of recompiling it (as every historic Makefile did).
    """

    name: str
    sources: list[str]
    # Directory (relative to SAL_WORK_DIR) the binary is copied to after the
    # build, so it ends up where the Makefile based build used to put it.
    output_dir: str
    compile_options: list[str] = dataclasses.field(default_factory=list)
    # Extra include directories (relative to SAL_WORK_DIR).
    include_dirs: list[str] = dataclasses.field(default_factory=list)
    # "test" (sacpp_*_commander & co), "sample" (per topic pub/sub) ...
    group: str = "test"
