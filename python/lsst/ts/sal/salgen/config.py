"""Run-time configuration of the generator, read from the environment.

Replaces the global variables the TCL scripts pulled out of ``env()``.
Only ``SAL_WORK_DIR`` and ``TS_XML_DIR`` are mandatory; everything else has a
default derived from the location of this package.
"""

from __future__ import annotations

import dataclasses
import os
import subprocess
from pathlib import Path

from .log import SalGenError

__all__ = ["Config", "OPTION_WORDS"]

# Words recognised on the command line (anything else must be a subsystem).
OPTION_WORDS = (
    "validate cpp java lib link maven tcl icd labview html apidoc rpm sal verbose "
    "fastest generate upload cmake"
).split()

_PKG_DIR = Path(__file__).resolve().parent
# <ts_sal>/python/lsst/ts/sal/salgen -> <ts_sal>/lsstsal
_LSSTSAL_DIR = _PKG_DIR.parents[4] / "lsstsal"


def _env_path(name: str, default: Path | None = None) -> Path | None:
    value = os.environ.get(name)
    if value:
        return Path(value)
    return default


@dataclasses.dataclass
class Config:
    """All settings a generator step may need."""

    work_dir: Path
    ts_xml_dir: Path
    sal_home: Path
    ts_sal_dir: Path
    sal_prefix: Path
    sal_version: str
    xml_version: str
    avro_release: str
    topic_subname: str
    kafka_prefix: str
    options: set[str] = dataclasses.field(default_factory=set)
    rel_version: str = ""

    # ------------------------------------------------------------------ paths
    @property
    def scripts_dir(self) -> Path:
        """Historic ``$SAL_DIR`` (lsstsal/scripts)."""
        return self.sal_home / "scripts"

    @property
    def templates_dir(self) -> Path:
        """Legacy text templates shipped with ts_sal."""
        return self.scripts_dir / "code" / "templates"

    @property
    def jinja_dir(self) -> Path:
        """Jinja2 templates of the Python generator."""
        return _PKG_DIR / "templates"

    @property
    def cmake_dir(self) -> Path:
        """Shared CMake modules (SALDependencies.cmake, ...)."""
        return self.sal_home / "cmake"

    @property
    def sal_interfaces_dir(self) -> Path:
        return self.ts_xml_dir / "python" / "lsst" / "ts" / "xml" / "data" / "sal_interfaces"

    @property
    def avsc_interfaces_dir(self) -> Path:
        return self.ts_xml_dir / "python" / "lsst" / "ts" / "xml" / "data" / "interfaces"

    @property
    def avro_templates(self) -> Path:
        return self.work_dir / "avro-templates"

    def has(self, option: str) -> bool:
        return option in self.options

    @property
    def verbose(self) -> bool:
        return "verbose" in self.options

    @property
    def sal_release(self) -> str:
        if self.rel_version:
            return f"{self.xml_version}-{self.sal_version}.{self.rel_version}"
        return f"{self.xml_version}-{self.sal_version}"

    # ---------------------------------------------------------- construction
    @classmethod
    def from_env(cls, options: set[str] | None = None, rel_version: str = "") -> "Config":
        work_dir = _env_path("SAL_WORK_DIR")
        if work_dir is None:
            raise SalGenError("SAL_WORK_DIR is not set")
        if not work_dir.exists():
            raise SalGenError(f"Working directory {work_dir} does not exist")
        ts_xml_dir = _env_path("TS_XML_DIR")
        if ts_xml_dir is None or not ts_xml_dir.exists():
            raise SalGenError("Please adjust setup.env so that TS_XML_DIR is correct")

        sal_home = _env_path("SAL_HOME", _LSSTSAL_DIR)
        assert sal_home is not None
        ts_sal_dir = _env_path("TS_SAL_DIR", sal_home.parent)
        assert ts_sal_dir is not None
        sal_prefix = _env_path("LSST_SAL_PREFIX", Path("/usr/local"))
        assert sal_prefix is not None

        return cls(
            work_dir=work_dir,
            ts_xml_dir=ts_xml_dir,
            sal_home=sal_home,
            ts_sal_dir=ts_sal_dir,
            sal_prefix=sal_prefix,
            sal_version=read_sal_version(ts_sal_dir),
            xml_version=read_xml_version(ts_xml_dir),
            avro_release=os.environ.get("AVRO_RELEASE", "1.12.0"),
            topic_subname=os.environ.get("LSST_TOPIC_SUBNAME", "sal"),
            kafka_prefix=os.environ.get("LSST_KAFKA_PREFIX", "sal"),
            options=set(options or ()),
            rel_version=rel_version,
        )


def read_sal_version(ts_sal_dir: Path) -> str:
    """SAL version: ``$TS_SAL_DIR/version`` or ``git describe`` of ts_sal."""
    version_file = ts_sal_dir / "version"
    if version_file.exists():
        return version_file.read_text().rstrip("\n")
    try:
        out = subprocess.run(
            ["git", "describe", "--tags", "--dirty"],
            cwd=ts_sal_dir,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        return out.strip().lstrip("v")
    except (OSError, subprocess.CalledProcessError) as err:
        raise SalGenError(f"Cannot determine SAL version: no {version_file} and git failed ({err})")


def read_xml_version(ts_xml_dir: Path) -> str:
    """ts_xml version from ``git describe`` (TCL: ``string trim ... v``)."""
    try:
        out = subprocess.run(
            ["git", "describe", "--tags", "--dirty"],
            cwd=ts_xml_dir,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError) as err:
        raise SalGenError(f"Cannot determine ts_xml version in {ts_xml_dir}: {err}")
    return out.strip().strip("v")
