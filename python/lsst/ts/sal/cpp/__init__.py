"""``sal cpp`` step: C++ SAL API generation (owner: C++ library port).

Port of the ``sal`` + ``cpp`` branch of salgeneratorKafka: clearAssets,
makesalincl (gensimplesampleKafka.tcl), genGenericCodes/genTelemetryCodes
(gensalcodesKafka.tcl -> makesalcode -> addSALKAFKAtypes) and checkAssets.
Test and sample programs are delegated to :mod:`lsst.ts.sal.salgen.cpp.testprogs`.

Nothing is compiled here and no Makefiles are written; the build is done by
CMake (:mod:`lsst.ts.sal.salgen.build`).
"""

from __future__ import annotations

import shutil
from pathlib import Path

from ..config import Config
from ..cpptypes import CppProgram, Fragments
from ..log import SalGenError, stdlog, warn_banner
from ..model import Interface
from ..sysdict import SystemDictionary
from .avro import generate_avro_cpp, topic_schemas
from .fragments import build_fragments, fragments_for_structs, fragments_requested, write_fragment_files
from .headers import write_struct_headers
from .library import generate_library_sources
from .structs import parse_topic_structs
from ._jinja_render import JinjaRender

__all__ = ["generate_sal_cpp", "build_fragments"]


def clear_assets(config: Config, subsys: str) -> None:
    """clearAssets (cpp part): remove previous <subsys>/cpp and <subsys>_*/cpp."""
    work = config.work_dir
    for path in [work / subsys / "cpp", *sorted(work.glob(f"{subsys}_*/cpp"))]:
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        elif path.exists() or path.is_symlink():
            path.unlink()


def _remove_stale_fragments(include_dir: Path, subsys: str) -> None:
    # TCL removed include/SAL_<subsys>* which also hit other subsystems
    # sharing the prefix (e.g. ATDome -> ATDomeTrajectory); only the
    # fragment files of this subsystem are removed here.
    for path in include_dir.glob(f"SAL_{subsys}_*.tmp"):
        path.unlink()


def make_sal_includes(config: Config, iface: Interface) -> Fragments:
    """makesalincl: Avro headers, SAL_<subsys>C.h/LV.h and the code fragments."""
    subsys = iface.subsys
    work = config.work_dir
    (config.avro_templates / "sal").mkdir(parents=True, exist_ok=True)
    src_dir = work / subsys / "cpp" / "src"
    src_dir.mkdir(parents=True, exist_ok=True)
    include_dir = work / "include"
    include_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(config.include_dir / "SAL_defines.h", include_dir / "SAL_defines.h")
    _remove_stale_fragments(include_dir, subsys)

    generate_avro_cpp(config, subsys)
    structs = parse_topic_structs(src_dir, iface)
    write_struct_headers(src_dir, subsys, structs)
    return fragments_for_structs(subsys, structs)


def telemetry_topic_names(config: Config, subsys: str) -> list[str]:
    """Topics genTelemetryCodes made a <subsys>_<name> directory for."""
    names = []
    for schema in topic_schemas(config, subsys):
        parts = schema.stem.split("_")
        if len(parts) > 1 and parts[1] not in ("command", "logevent", "ackcmd"):
            names.append("_".join(parts[1:]))
    return names


def _force_symlink(target: Path, link: Path) -> None:
    if link.is_symlink() or link.exists():
        link.unlink()
    link.symlink_to(target)


def make_topic_dirs(config: Config, subsys: str) -> None:
    """makesaldirs + the SAL_<subsys>.{cpp,h} links of makesalcode."""
    src = config.work_dir / subsys / "cpp" / "src"
    for name in telemetry_topic_names(config, subsys):
        topic_src = config.work_dir / f"{subsys}_{name}" / "cpp" / "src"
        topic_src.mkdir(parents=True, exist_ok=True)
        for suffix in ("cpp", "h"):
            _force_symlink(src / f"SAL_{subsys}.{suffix}", topic_src / f"SAL_{subsys}.{suffix}")


def check_assets(config: Config, subsys: str) -> None:
    """checkAssets (cpp part), restricted to the generated sources."""
    src = config.work_dir / subsys / "cpp" / "src"
    for name in (f"SAL_{subsys}.cpp", f"SAL_{subsys}.h", f"SAL_{subsys}C.h"):
        path = src / name
        if not path.exists():
            raise SalGenError(f"Failed to generate {path}")
        if path.stat().st_size == 0:
            raise SalGenError(f"Failed to generate {path} - size=0")


def _test_programs(
    config: Config, sysdict: SystemDictionary, iface: Interface, fragments: Fragments
) -> list[CppProgram]:
    from . import testprogs

    try:
        return testprogs.generate_test_programs(config, sysdict, iface, fragments)
    except NotImplementedError:
        warn_banner("WARNING : C++ test program generation is not implemented yet")
        return []


def generate_sal_cpp(config: Config, sysdict: SystemDictionary, iface: Interface) -> list[CppProgram]:
    """Generate all C++ sources for *iface*; return the programs to build."""
    JinjaRender().set_directory(config.jinja_dir / "cpp" / "lib")

    subsys = iface.subsys
    clear_assets(config, subsys)
    if not iface.has_commands:
        warn_banner(f"WARNING : No Command definitions found for {subsys}")
    stdlog(f"calling salavrogen {subsys} cpp")
    fragments = make_sal_includes(config, iface)
    if fragments_requested():
        write_fragment_files(config.work_dir / "include", subsys, fragments)
    iface.update_revcodes(config)

    stdlog(f"Processing {subsys} Types, Commands, and Events in {config.work_dir}")
    generate_library_sources(config, iface, fragments)
    make_topic_dirs(config, subsys)
    programs = _test_programs(config, sysdict, iface, fragments)
    check_assets(config, subsys)
    return programs
