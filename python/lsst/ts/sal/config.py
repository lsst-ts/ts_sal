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

import lsst.ts.sal
import lsst.ts.xml

from .log import SalGenError

__all__ = ["Config", "OPTION_WORDS"]

# Words recognised on the command line (anything else must be a subsystem).
OPTION_WORDS = (
    "validate cpp java lib link maven tcl icd labview html apidoc rpm sal verbose "
    "fastest generate upload cmake"
).split()

_PKG_DIR = Path(__file__).resolve().parent
_DATA_DIR = _PKG_DIR / "salgen"


def _env_path(name: str, default: Path | None = None) -> Path | None:
    value = os.environ.get(name)
    if value:
        return Path(value)
    return default


@dataclasses.dataclass
class Config:
    """All settings a generator step may need."""

    xml_dir: Path
    data_dir: Path
    work_dir: Path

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
    def jinja_dir(self) -> Path:
        """Jinja2 templates of the Python generator."""
        return self.data_dir / "templates"

    @property
    def cmake_dir(self) -> Path:
        """Shared CMake modules (SALDependencies.cmake, ...)."""
        return self.data_dir / "cmake"

    @property
    def code_templates_dir(self) -> Path:
        return self.data_dir / "code" / "templates"

    @property
    def include_dir(self) -> Path:
        """Shared header files."""
        return self.data_dir / "include"

    @property
    def java_dir(self) -> Path:
        """Returns path to Java supporting files."""
        return self.data_dir / "java"

    @property
    def apidoc_dir(self) -> Path:
        """Doxygen configuration of the ``apidoc`` step."""
        return self.data_dir / "apidoc"

    @property
    def sal_interfaces_dir(self) -> Path:
        return self.xml_dir / "data" / "sal_interfaces"

    @property
    def avsc_interfaces_dir(self) -> Path:
        return self.xml_dir / "data" / "interfaces"

    @property
    def avro_templates(self) -> Path:
        return self.work_dir / "avro-templates"

    @property
    def ts_sal_dir(self) -> Path:
        """ts_sal checkout: ``TS_SAL_DIR``, or the tree of an editable install.

        ``apidoc`` writes its HTML there, ``rpm`` needs files from it.
        """
        path = _env_path("TS_SAL_DIR", _PKG_DIR.parents[3])
        assert path is not None
        if not (path / "lsstsal" / "scripts").is_dir():
            raise SalGenError(f"{path} is not a ts_sal checkout, please set TS_SAL_DIR")
        return path

    @property
    def scripts_dir(self) -> Path:
        """Supporting files of the ``rpm`` step."""
        return self.ts_sal_dir / "lsstsal" / "scripts"

    def has(self, option: str) -> bool:
        return option in self.options

    @property
    def verbose(self) -> bool:
        return self.has("verbose")

    @property
    def sal_release(self) -> str:
        if self.rel_version:
            return f"{self.xml_version}-{self.sal_version}.{self.rel_version}"
        return f"{self.xml_version}-{self.sal_version}"

    # ---------------------------------------------------------- construction
    @classmethod
    def from_env(cls, options: set[str] | None = None, rel_version: str = "") -> "Config":
        cls.work_dir = _env_path("SAL_WORK_DIR", Path(os.environ.get("HOME")) / "sal_work")
        if cls.work_dir is None:
            raise SalGenError("SAL_WORK_DIR is not set")
        if not cls.work_dir.exists():
            raise SalGenError(f"Working directory {cls.work_dir} does not exist")

        cls.xml_dir = _env_path("TS_XML_DIR", Path(lsst.ts.xml.__file__).resolve().parent)
        if cls.xml_dir is None or not cls.xml_dir.exists():
            raise SalGenError(f"Please adjus TS_XML_DIR ({cls.xml_dir}) so it is correct")

        cls.data_dir = _env_path("TS_SAL_DATA_DIR", Path(lsst.ts.sal.__file__).resolve().parent / "data")
        if cls.data_dir is None or not cls.data_dir.exists():
            raise SalGenError(f"Please adjust TS_SAL_DATA_DIR ({cls.data_dir}) so it is correct")

        sal_prefix = _env_path("LSST_SAL_PREFIX", Path("test"))
        assert sal_prefix is not None

        return cls(
            work_dir=cls.work_dir,
            xml_dir=cls.xml_dir,
            data_dir=cls.data_dir,
            sal_prefix=sal_prefix,
            sal_version=lsst.ts.sal.__version__,
            xml_version=lsst.ts.xml.__version__,
            avro_release=os.environ.get("AVRO_RELEASE", "1.12.0"),
            topic_subname=os.environ.get("LSST_TOPIC_SUBNAME", "sal"),
            kafka_prefix=os.environ.get("LSST_KAFKA_PREFIX", "sal"),
            options=set(options or ()),
            rel_version=rel_version,
        )
