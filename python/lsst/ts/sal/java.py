"""``sal java`` step: the (Kafka) Java SAL API sources.

Port of the Java code paths reachable from ``salgeneratorKafka <subsys> sal
java``:

* ``clearAssets`` (utilitiesKafka.tcl), java part;
* ``makesalincl`` (gensimplesampleKafka.tcl) - only its language independent
  part runs for java;
* ``genGenericCodes`` -> ``makesalcmdevt``/``makesalcode`` for the
  ``<subsys>_notused`` pseudo topic, which produces everything under
  ``<subsys>/java``: ``Makefile.saj_<subsys>_types``, ``ErrorHandler.java``,
  ``salActor.java``, ``salUtils.java`` and ``SAL_<subsys>.java``
  (``addSALKAFKAtypes`` in gensalgetputKafka.tcl), plus the empty
  ``saj_<subsys>_types.jar`` placeholders;
* ``genTelemetryCodes`` - only runs the external ``make_salUtils`` script.

Everything else the TCL Java generator could produce (per topic
publisher/subscriber samples, getSample/putSample, command/event alias
methods, single process tests, ``modJsonForJava``) is commented out or
otherwise unreachable in the TCL and therefore not ported.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from .config import Config
from .javagen import check_topic_types, render, substitute, touch
from .log import stdlog, trace
from .model import Interface, avro_namespace
from .sysdict import SystemDictionary

__all__ = ["generate_sal_java"]

# Pseudo topic name used by genGenericCodes.
NOTUSED = "notused"


@dataclass(frozen=True)
class _Actor:
    name: str
    revcode: str
    topic_type: str


def generate_sal_java(config: Config, sysdict: SystemDictionary, iface: Interface) -> None:
    base = iface.subsys
    work = config.work_dir
    clear_assets(config, base)
    check_topic_types(iface)

    inclfile = make_sal_incl(config, iface)
    # TCL printed both the catch result and the returned value.
    stdlog(str(inclfile))
    stdlog(str(inclfile))

    # genGenericCodes -> makesalcmdevt java: logs only (no java branch).
    stdlog(f"Processing {base} Types, Commands, and Events in {work}")
    make_sal_code(config, sysdict, iface)
    shutil.rmtree(work / f"{base}_{NOTUSED}", ignore_errors=True)

    gen_telemetry_codes(config, iface)


# --------------------------------------------------------------- clean up
def clear_assets(config: Config, base: str) -> None:
    """Java part of clearAssets: drop ``<base>/java`` and ``<base>_*/java``."""
    trace(f">>> clearAssets {base}")
    work = config.work_dir
    for path in [work / base / "java", *sorted(work.glob(f"{base}_*/java"))]:
        _remove(path)
    # Never matches anything (the maven directory is <subsys>-<release>), but
    # kept for fidelity.
    _remove(work / "maven" / f"{base}_{config.sal_version}")
    trace(f"<<< clearAssets {base}")


def _remove(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


# ------------------------------------------------------------ makesalincl
def make_sal_incl(config: Config, iface: Interface) -> Path:
    """Language independent part of makesalincl; returns the sal json path."""
    base = iface.subsys
    work = config.work_dir
    (work / "avro-templates" / "sal").mkdir(parents=True, exist_ok=True)
    (work / base / "cpp" / "src").mkdir(parents=True, exist_ok=True)
    (work / "include").mkdir(parents=True, exist_ok=True)
    shutil.copy(config.templates_dir / "SAL_defines.h", work / "include" / "SAL_defines.h")
    # makesalincl wipes include/SAL_<base>* and, with cpp selected,
    # regenerates them. As the cpp step runs before this one when both
    # languages are requested, only wipe them for a java-only run.
    if not config.has("cpp"):
        for path in (work / "include").glob(f"SAL_{base}*"):
            path.unlink()
    iface.update_revcodes(config)
    return work / "avro-templates" / "sal" / f"sal_{base}.json"


# ------------------------------------------------------------ makesalcode
def make_sal_dirs(config: Config, base: str, name: str) -> None:
    """makesaldirs: directory skeleton and empty ``.depend`` files."""
    if name.split("_")[-1] == "enums" or name == "hash_table":
        return
    work = config.work_dir
    topic_dir = work / f"{base}_{name}"
    for sub in (
        topic_dir / "cpp" / "src",
        topic_dir / "cpp" / "standalone",
        topic_dir / "java" / "src" / "org" / "lsst" / "sal" / base / name,
        topic_dir / "java" / "standalone",
        work / base / "java" / "src" / "org" / "lsst" / "sal",
        work / base / "cpp" / "src",
    ):
        sub.mkdir(parents=True, exist_ok=True)
    for path in (
        work / base / "java" / "src" / f".depend.Makefile.saj_{base}_cmdctl",
        work / base / "java" / "src" / f".depend.Makefile.saj_{base}_event",
        topic_dir / "java" / "standalone" / f".depend.Makefile.saj_{base}_{name}_pub",
        topic_dir / "java" / "standalone" / f".depend.Makefile.saj_{base}_{name}_sub",
        topic_dir / "cpp" / "standalone" / f".depend.Makefile.sacpp_{base}_{name}_pub",
        topic_dir / "cpp" / "standalone" / f".depend.Makefile.sacpp_{base}_{name}_sub",
        work / base / "cpp" / "src" / f".depend.Makefile.sacpp_{base}_cmd",
        work / base / "cpp" / "src" / f".depend.Makefile.sacpp_{base}_event",
        work / base / "cpp" / "src" / f".depend.Makefile.sacpp_{base}_testcommands",
        work / base / "cpp" / "src" / f".depend.Makefile.sacpp_{base}_testevents",
    ):
        touch(path)


def make_sal_code(config: Config, sysdict: SystemDictionary, iface: Interface) -> None:
    """makesalcode <json> <base> notused java.

    Only the files below ``<base>/`` and ``lib/`` are kept: the TCL also
    wrote ``<base>_notused/...`` copies (ErrorHandler.java, salActor.java,
    SAL_<base>.java, a ``.run`` script) but genGenericCodes deletes that
    directory right afterwards, so they are not generated here.
    """
    base = iface.subsys
    work = config.work_dir
    tmpl = config.templates_dir
    ident = f"{base}_{NOTUSED}"
    stdlog(f"Processing {base} {NOTUSED} in {work}")
    make_sal_dirs(config, base, NOTUSED)

    src = work / base / "java" / "src"
    makefile = (tmpl / "Makefile.saj_SAL_Kafkatypes.template").read_text()
    (src / f"Makefile.saj_{base}_types").write_text(
        substitute(makefile, ("saj_SAL_types", f"saj_{base}_types"), ("_SAL_", f"_{ident}_"), ("SALData", base))
    )
    shutil.copy(tmpl / "ErrorHandlerKafka.java", src / "ErrorHandler.java")

    stdlog(f"calling addSALKAFKAtypes {ident} java {base}")
    check_topic_types(iface)
    add_salkafka_types(config, sysdict, iface)
    stdlog(f"done addSALKAFKAtypes {ident} java {base}")

    touch(src / f"saj_{base}_types.jar")
    touch(work / "lib" / f"saj_{base}_types.jar")


# ------------------------------------------------------- addSALKAFKAtypes
def add_salkafka_types(config: Config, sysdict: SystemDictionary, iface: Interface) -> None:
    """Java branch of addSALKAFKAtypes plus the sreplace2 sed fix-ups."""
    base = iface.subsys
    tmpl = config.templates_dir
    pkg = config.work_dir / base / "java" / "src" / "org" / "lsst" / "sal"
    shutil.copy(tmpl / "salActorKafka.java", pkg / "salActor.java")
    shutil.copy(tmpl / "salUtils.java", pkg / "salUtils.java")

    rel = f"{base}/java/src/org/lsst/sal/SAL_{base}.java"
    print(f"Configuring {rel}", flush=True)
    keyed = sysdict[base].keyed
    type_support = render(
        config,
        "type_support.java.j2",
        base=base,
        actors=_actors(iface),
        namespace=avro_namespace(config),
        sal_version=config.sal_version,
        xml_version=config.xml_version,
        avro_release=config.avro_release,
    )
    out: list[str] = []
    lines = iter((tmpl / "SALKAFKA.java.template").read_text().splitlines())
    for rec in lines:
        if rec.startswith("// INSERT SAL IMPORTS"):
            out += [f"import org.lsst.sal.SAL_{base};", "import org.lsst.sal.salActor;", "import org.lsst.sal.salUtils;"]
        if rec.startswith("#ifdef SAL_SUBSYSTEM_ID_IS_KEYED"):
            out += _ifdef_region(lines, keyed)
        if rec.startswith("// INSERT TYPE SUPPORT"):
            out.append(type_support.removesuffix("\n"))
        elif not rec.startswith("#ifdef"):
            out.append(rec)
    text = "\n".join(out) + "\n"

    # sreplace2 (makesalcode)
    text = text.replace("SALData", base)
    if iface.has_commands:
        text = text.replace("SALResponse", f"ackcmd{iface.revcode(f'{base}_ackcmd', short=True)}")
    (pkg / f"SAL_{base}.java").write_text(text)


def _ifdef_region(lines: Iterator[str], keyed: bool) -> list[str]:
    """processifdefregion: keep the ``#ifdef`` or the ``#else`` branch."""
    kept: list[str] = []
    rec = next(lines)
    if keyed:
        while rec not in ("#endif", "#else"):
            kept.append(rec)
            rec = next(lines)
        while rec != "#endif":
            rec = next(lines)
    else:
        while rec not in ("#endif", "#else"):
            rec = next(lines)
        while rec != "#endif":
            rec = next(lines)
            if rec != "#endif":
                kept.append(rec)
    return kept


def _actors(iface: Interface) -> list[_Actor]:
    """ACTIVETOPICS with what addActorIndexesJava needs for each."""
    actors = []
    for name in iface.active_topics():
        kind = name.split("_")[0]
        actors.append(
            _Actor(
                name=name,
                revcode=iface.revcode(f"{iface.subsys}_{name}", short=True),
                topic_type=kind if kind in ("logevent", "command", "ackcmd") else "telemetry",
            )
        )
    return actors


# ------------------------------------------------------ genTelemetryCodes
def gen_telemetry_codes(config: Config, iface: Interface) -> None:
    """Java part of genTelemetryCodes: only builds salUtils nowadays.

    The TCL ran ``make_salUtils`` once per telemetry topic; the script is
    idempotent, so it is run once (when there is any telemetry).
    """
    base = iface.subsys
    for alias in iface.tlm_aliases:
        stdlog(f"DEPRECATED : Generating SAL Java code for {base}_{alias}.json")
    if iface.tlm_aliases:
        make_sal_utils(config)


def make_sal_utils(config: Config) -> None:
    """Run the ``make_salUtils`` shell script; failures are only logged."""
    script = shutil.which("make_salUtils") or str(config.ts_sal_dir / "bin" / "make_salUtils")
    if not Path(script).exists():
        script = str(config.sal_home.parent / "bin" / "make_salUtils")
    env = {**os.environ, "SAL_WORK_DIR": str(config.work_dir), "SAL_DIR": str(config.scripts_dir)}
    try:
        res = subprocess.run([script], cwd=config.work_dir, env=env, capture_output=True, text=True)
    except OSError as err:
        print(f"couldn't execute \"{script}\": {err}", file=sys.stderr, flush=True)
        return
    if res.returncode != 0 or res.stderr:
        print((res.stdout + res.stderr).rstrip("\n"), file=sys.stderr, flush=True)
    else:
        trace(res.stdout)
