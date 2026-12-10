"""``runtime-generatorKafka``: run salgeneratorKafka over every subsystem.

Usage: ``runtime-generatorKafka [validate] [cpp] [labview] [java] [lib] [rpm] [apidoc]``

Without arguments all stages run. Stages always run in the order above, each
over every subsystem of SALSubsystems.xml that has XML definitions (and the
matching runtime language for cpp/labview/java). Failures are reported and
the run continues. The java stage also builds the maven project and skips
MTMount; the rpm stage runs in ``$SAL_WORK_DIR``, the earlier ones in the
current directory (as in the TCL original).
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

from ..config import Config
from ..log import SalGenError, print_error
from ..sysdict import SystemDictionary
from .common import run_logged

__all__ = ["main", "STAGES"]

STAGES = ("validate", "cpp", "labview", "java", "lib", "rpm", "apidoc")
TITLES = {
    "validate": "Validating interfaces",
    "cpp": "Generating C++",
    "labview": "Generating LabVIEW",
    "java": "Generating Java",
    "lib": "Updating libraries",
    "rpm": "Updating RPMs",
    "apidoc": "Updating Documentation",
}


def _salgen(*args: str) -> None:
    res = run_logged(["salgeneratorKafka", *args])
    # TCL printed "$result $bad" with $result always empty (it set $results)
    print(f" {res.output}", flush=True)


def defined_subsystems(config: Config, sysdict: SystemDictionary) -> list[str]:
    """Subsystems with at least one ``<subsys>*.xml`` definition file."""
    return [s for s in sysdict.systems if list((config.sal_interfaces_dir / s).glob(f"{s}*.xml"))]


def run(config: Config, stages: set[str]) -> None:
    sysdict = SystemDictionary(config.sal_interfaces_dir)
    todo = defined_subsystems(config, sysdict)

    def langs(subsys: str) -> set[str]:
        return sysdict[subsys].runtime_languages

    for stage in STAGES:
        if stage not in stages:
            continue
        print(TITLES[stage], flush=True)
        if stage == "rpm":
            os.chdir(config.work_dir)
        for subsys in todo:
            if stage == "validate":
                _salgen(subsys, "validate")
            elif stage == "cpp" and "cpp" in langs(subsys):
                _salgen(subsys, "sal", "cpp")
            elif stage == "labview" and "labview" in langs(subsys):
                _salgen(subsys, "labview")
            elif stage == "java" and subsys != "MTMount" and "java" in langs(subsys):
                shutil.rmtree(Path(subsys) / "java", ignore_errors=True)
                _salgen(subsys, "sal", "java")
                _salgen(subsys, "maven")
            elif stage in ("lib", "rpm", "apidoc"):
                _salgen(subsys, stage)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    stages = set(STAGES) if not argv else set(argv)
    try:
        run(Config.from_env(), stages)
    except SalGenError as err:
        print_error(err)
        return err.code
    return 0
