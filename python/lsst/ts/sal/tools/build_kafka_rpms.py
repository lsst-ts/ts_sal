"""``buildKafkaRPMS`` / ``buildKafkaRPMStests``: build runtime RPMs of a CSC set.

Runs, in the current directory (which must be ``$SAL_WORK_DIR``), for each
CSC of :data:`CSCS`::

    salgeneratorKafka <csc> validate
    salgeneratorKafka <csc> sal cpp [fastest]
    salgeneratorKafka <csc> lib
    salgeneratorKafka <csc> rpm [<third argument>]

``buildKafkaRPMS`` passes ``fastest`` (sources only, no test programs),
``buildKafkaRPMStests`` builds the test programs as well. As in the TCL
original the *third* command line argument, if given, is appended to the rpm
step (typically ``version=<n>``). The first failing command stops the run.
"""

from __future__ import annotations

import sys
from pathlib import Path

from .common import run_logged

__all__ = ["CSCS", "build_rpms", "main", "main_tests"]

CSCS = "ATMCS ATPtg ESS Guider MTM1M3 MTM1M3TS MTMount MTPtg MTRotator MTVMS Test".split()


class ToolError(Exception):
    pass


def _salgen(*args: str) -> None:
    res = run_logged(["salgeneratorKafka", *args])
    if not res:
        raise ToolError(f"salgeneratorKafka {' '.join(args)} failed:\n{res.output}")


def build_rpms(tests: bool, rpm_args: list[str]) -> None:
    for csc in CSCS:
        print(f"Building {csc}", flush=True)
        _salgen(csc, "validate")
        _salgen(csc, "sal", "cpp", *([] if tests else ["fastest"]))
        _salgen(csc, "lib")
        _salgen(csc, "rpm", *rpm_args)
        rpms = Path("rpmbuild/RPMS/x86_64")
        if not rpms.is_dir():
            raise ToolError(f"ls: cannot access '{rpms}': No such file or directory")


def main(argv: list[str] | None = None, tests: bool = False) -> int:
    argv = sys.argv[1:] if argv is None else argv
    # TCL: [lindex $argv 2]
    rpm_args = [argv[2]] if len(argv) > 2 and argv[2] else []
    try:
        build_rpms(tests, rpm_args)
    except ToolError as err:
        print(err, file=sys.stderr)
        return 1
    return 0


def main_tests() -> int:
    """Entry point of ``buildKafkaRPMStests``."""
    return main(tests=True)
