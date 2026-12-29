"""``uploadKafkaRPMS``: deploy the built CSC RPMs to the Nexus ts_yum/test repo.

For each CSC of :data:`CSCS` every ``rpmbuild/RPMS/x86_64/<csc>*`` (relative
to the current directory) is uploaded with ``mvn deploy:deploy-file``. A CSC
without RPMs, or a failing upload, stops the run (as the TCL did).
"""

from __future__ import annotations

import sys
from pathlib import Path

from .common import run_logged

__all__ = ["CSCS", "NEXUS_URL", "upload_rpms", "main"]

CSCS = "ATPtg MTPtg MTMount MTRotator ESS ATMCS Guider MTM1M3 MTVMS Test".split()
NEXUS_URL = "https://repo-nexus.lsst.org/nexus/content/repositories/ts_yum/test"


class ToolError(Exception):
    pass


def deploy_command(rpm: Path) -> list[str]:
    return [
        "mvn",
        "deploy:deploy-file",
        "-DgroupId=lsst.org",
        "-DartifactId=project",
        "-Dversion=1.0.0",
        "-DgeneratePom=true",
        "-Dpackaging=rpm",
        "-DrepositoryId=nexus",
        f"-Durl={NEXUS_URL}",
        f"-Dfile={rpm}",
    ]


def upload_rpms(rpm_dir: Path = Path("rpmbuild/RPMS/x86_64")) -> None:
    for csc in CSCS:
        print(f"Uploading {csc}", flush=True)
        rpms = sorted(rpm_dir.glob(f"{csc}*"))
        if not rpms:
            raise ToolError(f'no files matched glob pattern "{rpm_dir}/{csc}*"')
        for rpm in rpms:
            res = run_logged(deploy_command(rpm))
            if not res:
                raise ToolError(f"upload of {rpm} failed:\n{res.output}")


def main(argv: list[str] | None = None) -> int:
    try:
        upload_rpms()
    except ToolError as err:
        print(err, file=sys.stderr)
        return 1
    return 0
