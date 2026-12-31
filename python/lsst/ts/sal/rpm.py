"""``rpm`` step: runtime RPMs of a subsystem.

Port of ``gensalrpmsKafka.tcl`` as driven by the ``rpm`` block of
``salgeneratorKafka``. For subsystem ``<S>`` it assembles, below
``$SAL_WORK_DIR``:

* ``<S>-<version>/opt/...``: the runtime tree (libraries, headers, jars,
  Avro schemas, the interface XML/HTML), packed into
  ``rpmbuild/SOURCES/<S>-<version>.tgz`` and copied to ``rpmbuild/BUILD``;
* ``rpmbuild/SPECS/ts_sal_<S>.spec`` listing every file of the tree;
* for subsystems with C++ runtime support, the same for ``<S>_test`` (the
  precompiled test programs);

then runs ``rpmbuild``. Once an RPM was built, the singleton packages
``ts_sal_utilsKafka``, ``ts_sal_runtime`` and ``ts_sal_ATruntime`` are
generated as well, unless already present in ``rpmbuild/RPMS``.

Deviation from the TCL: the runtime RPM ships ``<S>_model.json`` (the
persisted :class:`~lsst.ts.sal.model.Interface`) in ``opt/lsst/ts_sal/scripts``
instead of ``<S>_revCodes.tcl``. rpmbuild logs go to ``rpmbuild/`` instead
of ``/tmp``.

File order in the ``%files`` sections follows the TCL (``find`` over a
``cp -r`` copy, i.e. directory order), so specs come out identical to the
TCL ones when run on the same file system.
"""

from __future__ import annotations

import dataclasses
import re
import shutil
from pathlib import Path

from .config import Config
from .java import make_sal_utils
from .log import SalGenError, is_verbose, stdlog
from .maven import maven_release
from .jinja_render import JinjaRender
from .model import Interface
from .sysdict import SystemDictionary
from .tools.common import copy_asset, copy_tree, find_files, make_tarball, readdir_glob, run_logged

__all__ = ["run_rpm", "RpmBuilder", "short_version"]

RPMBUILD_DIRS = ("BUILD", "BUILDROOT", "RPMS", "SOURCES", "SPECS", "SRPMS")
TEST_PROGRAM_TYPES = "commander controller send log logger sender publisher subscriber".split()
SINGLETONS = ("ts_sal_utilsKafka", "ts_sal_runtime", "ts_sal_ATruntime")


class RpmError(Exception):
    """Aborts building one RPM (TCL: an uncaught ``exec`` error)."""


def short_version(version: str) -> str:
    """First three components of *version*: ``28.1.0-11-g8e6d97ef`` -> ``28.1.0``."""
    return ".".join(re.split(r"[.\-_]", version)[:3])


def _rm(path: Path) -> None:
    """``rm -fr path``."""
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    elif path.exists() or path.is_symlink():
        path.unlink()


def _merge_copy(src: Path, dest: Path) -> None:
    """``cp -r src dest/.`` where ``dest/<name of src>`` may already exist."""
    target = dest / src.name
    if src.is_dir() and not src.is_symlink():
        shutil.copytree(src, target, symlinks=True, dirs_exist_ok=True)
    else:
        shutil.copy(src, target, follow_symlinks=False)


@dataclasses.dataclass
class RpmBuilder:
    """State the TCL kept in globals (versions, RPMFILES) for one subsystem."""

    config: Config
    sysdict: SystemDictionary
    subsys: str

    def __post_init__(self) -> None:
        self.work = self.config.work_dir
        self.sal_version = short_version(self.config.sal_version)
        self.xml_version = short_version(self.config.xml_version)
        self.languages = self.sysdict[self.subsys].runtime_languages

    # ------------------------------------------------------------ versions
    @property
    def rpm_version(self) -> str:
        """``updateversioning``: ``<xml>`` or ``<xml>~<rel>``."""
        rel = self.config.rel_version
        return f"{self.xml_version}~{rel}" if rel else self.xml_version

    @property
    def spec_version(self) -> str:
        return self.rpm_version.replace("-", "~")

    @property
    def rpmbuild(self) -> Path:
        return self.work / "rpmbuild"

    # ---------------------------------------------------------------- tree
    def check_libraries(self) -> None:
        """Raise `SalGenError` when a C++ library the runtime RPM ships is missing."""
        if "cpp" not in self.languages:
            return
        libs = [self.work / "lib" / f"libSAL_{self.subsys}.{ext}" for ext in ("so", "a")]
        missing = [str(lib) for lib in libs if not lib.exists()]
        if missing:
            raise SalGenError(f"{', '.join(missing)} not found - run 'salgeneratorKafka {self.subsys} lib' first")

    def update_runtime(self, with_test: bool = False) -> None:
        """Port of ``updateruntime``: build the (test) runtime RPM."""
        subsys = self.subsys
        rpmname = f"{subsys}_test" if with_test else subsys
        base_name = f"{rpmname}-{self.rpm_version}"
        base = self.work / base_name
        sal = base / "opt" / "lsst" / "ts_sal"
        _rm(base)
        for sub in ("bin", "lib"):
            (sal / sub).mkdir(parents=True, exist_ok=True)
        for sub in RPMBUILD_DIRS:
            (self.rpmbuild / sub).mkdir(parents=True, exist_ok=True)

        if not with_test:
            self._fill_runtime(base, sal)
        else:
            self._fill_tests(sal / "bin")

        make_tarball(self.rpmbuild / "SOURCES" / f"{base_name}.tgz", self.work, base_name)
        build_copy = self.rpmbuild / "BUILD" / base_name
        _rm(build_copy)
        copy_tree(base, build_copy)
        files = [f[1:] for f in find_files(build_copy) if f.startswith("./opt")]

        _rm(self.work / f"rpm_{subsys}")
        (self.work / f"rpm_{subsys}").mkdir()
        spec_name = f"ts_sal_{subsys}_test.spec" if with_test else f"ts_sal_{subsys}.spec"
        spec = self.rpmbuild / "SPECS" / spec_name
        spec.write_text(
            JinjaRender().render("subsystem_test.spec.j2" if with_test else "subsystem.spec.j2",
                subsys=subsys,
                rpmversion=self.spec_version,
                release=self.sal_version,
                work_dir=self.work,
                files=files,
            )
        )
        log = self.rpmbuild / (f"makerpm_{subsys}_test.log" if with_test else f"makerpm_{subsys}.log")
        self._rpmbuild(spec, log, ["-bi", "-bl", "-v"], ["-bb", "-bl", "-v"])
        for name in SINGLETONS:
            self.update_singleton(name)

    def _fill_runtime(self, base: Path, sal: Path) -> None:
        subsys = self.subsys
        work = self.work
        cpp = "cpp" in self.languages
        for sub in ("include", "scripts", f"avro-templates/{subsys}", "lib", "doc"):
            (sal / sub).mkdir(parents=True, exist_ok=True)
        if "java" in self.languages:
            (sal / "jar").mkdir(exist_ok=True)
            copy_asset(work / "lib" / f"saj_{subsys}_types.jar", sal / "jar")
            mvn = f"{subsys}-{maven_release(self.config)}"
            copy_asset(work / "maven" / mvn / "target" / f"sal_{mvn}.jar", sal / "jar")
        xml_dest = base / "opt/lsst/ts_xml/python/lsst/ts/xml/data/sal_interfaces" / subsys
        xml_dest.mkdir(parents=True, exist_ok=True)
        if cpp:
            copy_asset(work / "lib" / f"libSAL_{subsys}.so", sal / "lib")
            copy_asset(work / "lib" / f"libSAL_{subsys}.a", sal / "lib")
        # TCL shipped avro-templates/<S>_revCodes.tcl here
        copy_asset(Interface.model_path(self.config, subsys), sal / "scripts")
        if cpp:
            src = work / subsys / "cpp" / "src"
            include = sal / "include"
            for name in (f"SAL_{subsys}.h", f"SAL_{subsys}_actors.h", f"SAL_{subsys}C.h"):
                copy_asset(src / name, include)
            if (src / f"SAL_{subsys}_enums.h").exists():
                copy_asset(src / f"SAL_{subsys}_enums.h", include)
            for hh in self._glob(src, ".hh"):
                copy_asset(hh, include)
            for schema in self._glob(self.config.avro_templates / subsys, ".json"):
                copy_asset(schema, sal / "avro-templates" / subsys)
        xml_src = self.config.sal_interfaces_dir / subsys
        for dtype in ("Commands", "Events", "Telemetry"):
            path = xml_src / f"{subsys}_{dtype}.xml"
            if path.exists():
                shutil.copy(path, xml_dest)
        self._copy(work / f"{subsys}_Generics.xml", xml_dest)
        for dtype in ("Commands", "Events", "Telemetry"):
            path = work / "html" / subsys / f"{subsys}_{dtype}.html"
            if path.exists():
                shutil.copy(path, xml_dest)

    def _fill_tests(self, bin_dir: Path) -> None:
        """Port of ``updatetests``: the precompiled test programs."""
        subsys = self.subsys
        for topic_dir in readdir_glob(self.work, prefix=f"{subsys}_"):
            if not (topic_dir / "cpp").is_dir():
                continue
            top = "_".join(topic_dir.name.split("_")[1:])
            standalone = Path(topic_dir.name) / "cpp" / "standalone"
            # relative paths: the TCL reported them relative to $SAL_WORK_DIR
            for suffix, kind in (("pub", "publisher"), ("sub", "subscriber")):
                rel = standalone / f"sacpp_{subsys}_{suffix}"
                dest = bin_dir / f"sacpp_{subsys}_{top}_{kind}"
                if (self.work / rel).exists():
                    copy_asset(self.work / rel, dest)
                else:
                    stdlog(f"Missing asset for RPM - {rel}")
            stdlog(f"Done {subsys} {top}")
        src = self.work / subsys / "cpp" / "src"
        for ttype in TEST_PROGRAM_TYPES:
            programs = readdir_glob(src, suffix=f"_{ttype}")
            if not programs:
                # TCL: the failing glob aborted the (silently caught) loop
                return
            for prog in programs:
                copy_asset(prog, bin_dir)
                stdlog(f"Done {subsys} {Path(subsys, 'cpp', 'src', prog.name)}")

    @staticmethod
    def _glob(directory: Path, suffix: str) -> list[Path]:
        found = readdir_glob(directory, suffix=suffix)
        if not found:
            raise RpmError(f'no files matched glob pattern "{directory}/*{suffix}"')
        return found

    @staticmethod
    def _copy(src: Path, dest: Path) -> None:
        try:
            shutil.copy(src, dest)
        except OSError as err:
            raise RpmError(f"cp: cannot stat '{src}': {err.strerror}")

    # ------------------------------------------------------------ rpmbuild
    def _rpmbuild(self, spec: Path, log: Path, *passes: list[str], qa_rpaths: bool = True) -> None:
        """Run rpmbuild once per pass; the last pass decides success (as sh did)."""
        log.write_text("")
        env = {"QA_RPATHS": "0x001F"} if qa_rpaths else None
        result = None
        for args in passes:
            result = run_logged(["rpmbuild", "--define", f"_topdir {self.rpmbuild}", *args, spec], log=log, env=env)
        output = log.read_text().rstrip("\n")
        if result is None or not result:
            raise RpmError(f"{output}\nchild process exited abnormally".lstrip("\n"))
        if output and is_verbose():
            stdlog(output)

    # ---------------------------------------------------------- singletons
    def update_singleton(self, name: str) -> None:
        """``updatesingletons``: generate *name* unless an RPM already exists."""
        if any((self.rpmbuild / "RPMS").glob(f"*/{name}-{self.sal_version}*")):
            return
        if name == "ts_sal_utilsKafka":
            self.generate_utils_rpm()
        elif name == "ts_sal_runtime":
            self.generate_meta_rpm(name, list(self.sysdict.systems))
        else:
            self.generate_meta_rpm(name, [s for s in self.sysdict.systems if s.startswith("AT")])

    def generate_meta_rpm(self, name: str, requires: list[str]) -> None:
        """``generatemetarpm``/``generateATmetarpm``."""
        spec = self.rpmbuild / "SPECS" / f"{name}.spec"
        spec.write_text(
            JinjaRender().render(f"{name}.spec.j2", rpmversion=self.spec_version, release=self.sal_version, requires=requires)
        )
        tag = "meta" if name == "ts_sal_runtime" else "atmeta"
        self._rpmbuild(spec, self.rpmbuild / f"makerpm-{tag}.log", ["-ba", "-v"], qa_rpaths=False)

    def generate_utils_rpm(self) -> None:
        """``generateUtilsrpm``: the ts_sal_utilsKafka package."""
        config = self.config
        version = self.sal_version
        spec = self.rpmbuild / "SPECS" / "ts_sal_utilsKafka.spec"
        spec.write_text(
            JinjaRender().render("ts_sal_utilsKafka.spec.j2", version=version, sal_version=version, work_dir=self.work)
        )
        base_name = f"ts_sal_utilsKafka-{version}"
        base = self.work / base_name
        build_copy = self.rpmbuild / "BUILD" / base_name
        # leftovers of an interrupted run
        _rm(base)
        _rm(build_copy)
        sal = base / "opt" / "lsst" / "ts_sal"
        for sub in ("etc/systemd/system", "opt/lsst/ts_sal/bin", "opt/lsst/ts_sal/lib/pkgconfig",
                    "opt/lsst/ts_sal/etc", "opt/lsst/ts_sal/include"):
            (base / sub).mkdir(parents=True, exist_ok=True)
        (base / "etc/systemd/system/ts_sal_settai.service").write_text(JinjaRender().render("ts_sal_settai.service.j2"))
        make_sal_utils(config)
        copy_asset(config.include_dir / "SAL_defines.h", sal / "include")
        copy_asset(self.work / "java" / "bin" / "set-tai", sal / "bin")
        copy_asset(config.ts_sal_dir / "bin" / "update_leapseconds", sal / "bin")
        copy_asset(config.sal_prefix / "bin" / "avrogencpp", sal / "bin")
        copy_asset(self.work / "java" / "lib" / "libsalUtils.so", sal / "lib")
        copy_asset(config.scripts_dir / "leap-seconds.list", sal / "etc")
        copy_asset(config.ts_sal_dir / "setupKafka.env", sal / "setup.env")
        prefix_lib = config.sal_prefix / "lib"
        for path in readdir_glob(prefix_lib):
            # cp -r into an existing directory merges (lib/pkgconfig)
            _merge_copy(path, sal / "lib")
        _merge_copy(config.sal_prefix / "include", sal)
        make_tarball(self.rpmbuild / "SOURCES" / f"{base_name}.tgz", self.work, base_name)
        copy_tree(base, build_copy)
        self._rpmbuild(spec, self.rpmbuild / "makerpm-utils.log", ["-bi", "-bl", "-v"], ["-bb", "-bl", "-v"])


def run_rpm(config: Config, sysdict: SystemDictionary, iface: Interface) -> None:
    """Build the runtime RPM, and the test runtime RPM for C++ subsystems."""
    JinjaRender().set_directory(config.jinja_dir / "rpm")

    builder = RpmBuilder(config, sysdict, iface.subsys)
    builder.check_libraries()
    steps = [(False, "runtime RPM")]
    if "cpp" in builder.languages:
        steps.append((True, "test runtime RPM"))
    failed = []
    for with_test, what in steps:
        stdlog(f"Building {what} for {iface.subsys} subsystem")
        try:
            builder.update_runtime(with_test)
        except RpmError as err:
            stdlog(str(err))
            failed.append(what)
    if failed:
        raise SalGenError(f"Building {' and '.join(failed)} for {iface.subsys} failed")
