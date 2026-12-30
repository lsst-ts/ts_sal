"""CMake project generation and building of the SAL C++ libraries.

Replaces the per-program Makefiles the TCL generator wrote
(Makefile.sacpp_<subsys>_testcommands, ..._pub/_sub, ...) and
bin/buildsharedlibKafka. For every interface one CMake project is written to
``$SAL_WORK_DIR/<subsys>/cpp/CMakeLists.txt``; it builds the SAL library once
(shared and static) and links all test/sample programs against it.

Environment variables honoured when configuring:

* ``CMAKE_TOOLCHAIN_FILE``, ``CMAKE_GENERATOR``, ``CMAKE_PREFIX_PATH``, ``CC``,
  ``CXX``, ``CXXFLAGS``, ``LDFLAGS`` ... - read by CMake itself.
* ``SAL_CMAKE_ARGS`` - extra arguments for the configure step (shell syntax),
  e.g. ``-DCMAKE_BUILD_TYPE=Release -Dschemaregistry_DIR=/opt/sr/lib/cmake/schemaregistry``.
* ``CMAKE_BUILD_PARALLEL_LEVEL`` / ``MAKEFLAGS`` - build parallelism; defaults
  to the number of CPUs.
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path

import jinja2

from .config import Config
from .cpptypes import CppProgram
from .log import SalGenError, stdlog
from .model import Interface
from .sysdict import SystemDictionary

__all__ = ["write_cmake_project", "configure", "cmake", "build", "install", "build_lib", "project_dir", "run"]


def project_dir(config: Config, subsys: str) -> Path:
    return config.work_dir / subsys / "cpp"


def build_dir(config: Config, subsys: str) -> Path:
    return project_dir(config, subsys) / "build"


def _cmake_version(config: Config) -> str:
    """CMake wants a numeric version; use the leading numbers of the XML version."""
    nums = re.findall(r"\d+", config.xml_version)[:3]
    return ".".join(nums) if nums else "0"


def _unique_targets(programs: list[CppProgram]) -> list[dict]:
    """Give every program a unique CMake target name.

    Several programs share an output name (every per-topic sample is called
    ``sacpp_<subsys>_pub``), so the target name includes the output directory
    when needed.
    """
    seen: dict[str, int] = {}
    for p in programs:
        seen[p.name] = seen.get(p.name, 0) + 1
    out = []
    for p in programs:
        target = p.name
        if seen[p.name] > 1:
            target = re.sub(r"[^A-Za-z0-9_]", "_", f"{p.output_dir}_{p.name}")
        out.append(
            {
                "target": target,
                "name": p.name,
                "output_dir": p.output_dir,
                "sources": p.sources,
                "compile_options": p.compile_options,
                "include_dirs": p.include_dirs,
            }
        )
    targets = [t["target"] for t in out]
    if len(set(targets)) != len(targets):
        raise SalGenError("duplicate C++ program definitions: " + ", ".join(sorted(targets)))
    return out


def write_cmake_project(
    config: Config, sysdict: SystemDictionary, iface: Interface, programs: list[CppProgram]
) -> Path:
    """Write ``<subsys>/cpp/CMakeLists.txt`` plus the shared CMake modules."""
    subsys = iface.subsys
    pdir = project_dir(config, subsys)
    cmake_dir = pdir / "cmake"
    cmake_dir.mkdir(parents=True, exist_ok=True)
    for name in ("SALDependencies.cmake", "SALConfig.cmake.in"):
        shutil.copyfile(config.cmake_dir / name, cmake_dir / name)

    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(config.jinja_dir / "cmake"),
        keep_trailing_newline=True,
        undefined=jinja2.StrictUndefined,
    )
    text = env.get_template("CMakeLists.txt.j2").render(
        subsys=subsys,
        keyed=sysdict[subsys].keyed,
        sal_version=config.sal_version,
        xml_version=config.xml_version,
        cmake_version=_cmake_version(config),
        programs=_unique_targets(programs),
    )
    path = pdir / "CMakeLists.txt"
    path.write_text(text)
    stdlog(f"Wrote {path} ({len(programs)} programs)")
    return path


def run(cmd: list[str], cwd: Path | None = None) -> None:
    """Run command in a given path.

    Parameters
    ----------
    cmd : `list[str]`
        Commands and arguments to execute.
    cwd : `Path`, optional
        Command working directory.
    """
    stdlog("+ " + shlex.join(cmd))
    res = subprocess.run(cmd, cwd=cwd)
    if res.returncode != 0:
        raise SalGenError(f"command failed ({res.returncode}): {shlex.join(cmd)}")


def cmake() -> str:
    """Returns cmake binary."""
    exe = shutil.which("cmake")
    if exe is None:
        raise SalGenError("cmake not found on PATH")
    return exe


def configure(config: Config, subsys: str, build_tests: bool = True, extra: list[str] | None = None) -> Path:
    """Run the CMake configure step (re-running it is cheap and idempotent)."""
    pdir = project_dir(config, subsys)
    if not (pdir / "CMakeLists.txt").exists():
        raise SalGenError(f"{pdir}/CMakeLists.txt not found - run 'salgeneratorKafka {subsys} sal cpp' first")
    bdir = build_dir(config, subsys)
    cmd = [cmake(), "-S", str(pdir), "-B", str(bdir)]
    if config.verbose:
        cmd += ["-DCMAKE_VERBOSE_MAKEFILE=1"]
    if not os.environ.get("CMAKE_GENERATOR") and not (bdir / "CMakeCache.txt").exists():
        cmd += ["-G", "Unix Makefiles"]
    # Old layout: libraries directly in <prefix>/lib (never lib64).
    cmd += [f"-DSAL_BUILD_TESTS={'ON' if build_tests else 'OFF'}", "-DCMAKE_INSTALL_LIBDIR=lib"]
    cmd += extra or []
    cmd += shlex.split(os.environ.get("SAL_CMAKE_ARGS", ""))
    run(cmd)
    return bdir


def build(config: Config, subsys: str, targets: list[str] | None = None) -> None:
    cmd = [cmake(), "--build", str(build_dir(config, subsys))]
    if "CMAKE_BUILD_PARALLEL_LEVEL" not in os.environ and "-j" not in os.environ.get("MAKEFLAGS", ""):
        cmd += ["--parallel", str(os.cpu_count() or 1)]
    for t in targets or []:
        cmd += ["--target", t]
    run(cmd)


def install(config: Config, subsys: str, prefix: Path | None = None) -> None:
    prefix = prefix or config.work_dir
    run([cmake(), "--install", str(build_dir(config, subsys)), "--prefix", str(prefix)])


def build_sal_cpp(config: Config, sysdict: SystemDictionary, iface: Interface, programs: list[CppProgram]) -> None:
    """Called after ``sal cpp`` generated the sources: write CMake and build.

    With the ``fastest`` option only the CMake project is written.
    """
    write_cmake_project(config, sysdict, iface, programs)
    if config.has("fastest"):
        stdlog("fastest: skipping the C++ build")
        return
    configure(config, iface.subsys, build_tests=True)
    build(config, iface.subsys)


def build_lib(config: Config, sysdict: SystemDictionary, subsys: str) -> None:
    """``lib`` step: build the SAL library and install it into $SAL_WORK_DIR.

    Results: ``lib/libSAL_<subsys>.so``, ``lib/libSAL_<subsys>.a``,
    ``include/SAL_<subsys>*.h`` and ``lib/cmake/SAL_<subsys>/``.
    """
    stdlog(f"Building shared library for {subsys} subsystem")
    tests = not config.has("fastest")
    configure(config, subsys, build_tests=tests)
    if tests:
        build(config, subsys)
    else:
        build(config, subsys, [f"SAL_{subsys}", f"SAL_{subsys}_static"])
    install(config, subsys)
