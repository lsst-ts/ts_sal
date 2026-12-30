"""C++ test and sample programs of the ``sal cpp`` step.

Port of the C++ parts of

* ``gencommandtestsKafka.tcl`` / ``geneventtestsKafka.tcl`` - one
  commander/controller (sender/logger) program per command (event),
* ``gencommandtestssinglefileKafka.tcl``, ``geneventtestssinglefileKafka.tcl``
  and ``gentelemetrytestssinglefileKafka.tcl`` - one program exercising all
  commands/events/telemetry topics (``genSingleProcessTests``),
* ``modpubsubexamples`` (gensalgetputKafka.tcl) plus the sed substitutions of
  ``makesalcode`` (gensimplesampleKafka.tcl) - the per telemetry topic
  ``<subsys>_<topic>/cpp/src/<subsys>_<topic>Data{Publisher,Subscriber}.cpp``,
* ``salcpptestgen`` - the ``sacpp_TestWithSalobj*.cpp`` copies for ``Test``.

Only the sources are written here. Instead of the historic Makefiles, a
:class:`~lsst.ts.sal.salgen.cpptypes.CppProgram` is returned for every executable they
built; the CMake layer builds those.
"""

from __future__ import annotations

import dataclasses
import functools
from pathlib import Path

import jinja2

from ..config import Config
from ..cpptypes import CppProgram, Fragments
from ..log import SalGenError, stdlog
from ..model import Interface
from ..sysdict import SystemDictionary

__all__ = ["generate_test_programs"]

KEYED_DEFINE = "-DSAL_SUBSYSTEM_ID_IS_KEYED"

# Non generic compiler flags of the historic Makefiles (generic ones such as
# -g, -fPIC, -Wall, -D_REENTRANT and $(SAL_CPPFLAGS) are left to CMake).
_FLAGS_PER_TOPIC_TESTS = ["-fpermissive", "-Wno-format", "-Wno-write-strings"]  # Makefile.sacpp_SALKafka_test*.template
_FLAGS_ALL_COMMANDS = ["-fpermissive", "-Wno-unused-variable", "-Wno-write-strings"]  # insertMakeFile
_FLAGS_ALL_EVENTS_TELEMETRY = ["-fpermissive", "-Wno-write-strings"]  # insert{Events,Telemetry}MakeFile
_FLAGS_SAMPLES = ["-fpermissive", "-Wno-switch", "-Wno-format", "-Wno-write-strings"]  # Makefile.sacpp_SALKafka_{pub,sub}
_FLAGS_SALOBJ = _FLAGS_SAMPLES  # Makefile.sacpp_KafkaTestWithSalobj (never keyed)


# --------------------------------------------------------------------- helpers
def _gets(text: str) -> list[str]:
    """Split *text* into lines like a TCL ``while {[gets $f line] > -1}`` loop."""
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return lines


def _puts(lines: list[str]) -> str:
    """Inverse of :func:`_gets`: every line terminated by a newline (TCL puts)."""
    return "".join(f"{line}\n" for line in lines)


def _nl_last_number(text: str) -> int:
    """``[string range [exec nl FILE | tail -1] 0 8]`` evaluated by ``expr``.

    ``nl`` numbers non-empty lines only; when the last line is empty (or the
    file is empty) the result is blank, which ``expr`` reads as 0.
    """
    lines = _gets(text)
    if not lines or lines[-1] == "":
        return 0
    return sum(1 for line in lines if line != "")


@functools.cache
def _environment(template_dir: Path) -> jinja2.Environment:
    return jinja2.Environment(
        loader=jinja2.FileSystemLoader(template_dir),
        keep_trailing_newline=True,
        trim_blocks=True,
        lstrip_blocks=True,
        undefined=jinja2.StrictUndefined,
        autoescape=False,
    )


@dataclasses.dataclass
class _TopicFragments:
    """Template context of one topic in the single file tests."""

    alias: str
    pub: list[str]
    sub: list[str]


class _Generator:
    """State of one ``generate_test_programs`` call."""

    def __init__(self, config: Config, iface: Interface, fragments: Fragments) -> None:
        self.config = config
        self.iface = iface
        self.subsys = iface.subsys
        self.fragments = fragments
        self.work = config.work_dir
        self.src_rel = f"{self.subsys}/cpp/src"
        self.programs: list[CppProgram] = []
        self.env = _environment(config.jinja_dir / "cpp" / "tests")

    # ............................................................ plumbing
    def fragment(self, name: str, kind: str) -> str:
        try:
            return self.fragments[name][kind]
        except KeyError:
            raise SalGenError(f"Missing C++ code fragment SAL_{self.subsys}_{name}{kind}.tmp") from None

    def write(self, rel: str, text: str) -> str:
        path = self.work / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return rel

    def render(self, template: str, rel: str, **context: object) -> str:
        text = self.env.get_template(template).render(subsys=self.subsys, keyed=self.iface.keyed, **context)
        return self.write(rel, text)

    def keyed_flags(self, flags: list[str], keyed: bool | None = None) -> list[str]:
        keyed = self.iface.keyed if keyed is None else keyed
        return flags + [KEYED_DEFINE] if keyed else list(flags)

    def add(self, name: str, source: str, output_dir: str, flags: list[str], group: str) -> None:
        # Effective -I directories of the historic Makefiles (they are also
        # what the SAL library exports): <subsys>/cpp/src, <subsys>/cpp and
        # $(SAL_WORK_DIR)/include.
        self.programs.append(
            CppProgram(
                name=name,
                sources=[source],
                output_dir=output_dir,
                compile_options=flags,
                include_dirs=[self.src_rel, f"{self.subsys}/cpp", "include"],
                group=group,
            )
        )

    # ................................................. per topic tests
    def command_tests(self) -> None:
        """gencommandtestscpp + Makefile.sacpp_<subsys>_testcommands."""
        if self.subsys == "LOVE":
            return
        flags = self.keyed_flags(_FLAGS_PER_TOPIC_TESTS)
        for alias in self.iface.cmd_aliases:
            topic = self.iface.commands.get(alias)
            if topic is None:
                continue
            name = f"command_{alias}"
            stdlog(f"\t: command test send for = {alias}")
            cargs = self.fragment(name, "Cargs")
            base = f"{self.src_rel}/sacpp_{self.subsys}_{alias}"
            cmd = self.render(
                "commander.cpp.j2",
                f"{base}_commander.cpp",
                alias=alias,
                numargs=_nl_last_number(cargs) + 1,
                plist=" ".join(topic.plist),
                cargs=_gets(cargs),
            )
            stdlog(f"\t: controller test receive for = {alias}")
            ctl = self.render(
                "controller.cpp.j2", f"{base}_controller.cpp", alias=alias, csub=_gets(self.fragment(name, "Csub"))
            )
            self.add(f"sacpp_{self.subsys}_{alias}_commander", cmd, self.src_rel, flags, "test")
            self.add(f"sacpp_{self.subsys}_{alias}_controller", ctl, self.src_rel, flags, "test")

    def event_tests(self) -> None:
        """geneventtestscpp + Makefile.sacpp_<subsys>_testevents."""
        flags = self.keyed_flags(_FLAGS_PER_TOPIC_TESTS)
        for alias in self.iface.evt_aliases:
            topic = self.iface.events.get(alias)
            if topic is None:
                continue
            name = f"logevent_{alias}"
            stdlog(f"\t: log event test send for = {alias}")
            base = f"{self.src_rel}/sacpp_{self.subsys}_{alias}"
            snd = self.render(
                "send.cpp.j2",
                f"{base}_send.cpp",
                alias=alias,
                numargs=len(topic.plist) + 1,
                plist=" ".join(topic.plist),
                cargs=_gets(self.fragment(name, "Cargs")),
            )
            stdlog(f"\t: log event test receive for = {alias}")
            log = self.render("log.cpp.j2", f"{base}_log.cpp", alias=alias, csub=_gets(self.fragment(name, "Csub")))
            self.add(f"sacpp_{self.subsys}_{alias}_send", snd, self.src_rel, flags, "test")
            self.add(f"sacpp_{self.subsys}_{alias}_log", log, self.src_rel, flags, "test")

    # ................................................. single file tests
    def single_file_tests(self) -> None:
        """genSingleProcessTests.

        checkTopicTypes always defines CMD/EVENT/TLM_ALIASES, so all three
        pairs are generated even when a subsystem has no topics of a kind.
        (The intended LOVE exclusion never matched: ``$base ==" LOVE"``.)
        Unlike the per topic tests, no ``param`` check is made here.
        """
        kinds = (
            # fragment prefix, aliases, program roles, flags, keyed define allowed
            ("command_", self.iface.cmd_aliases, ("commander", "controller"), _FLAGS_ALL_COMMANDS, True),
            ("logevent_", self.iface.evt_aliases, ("sender", "logger"), _FLAGS_ALL_EVENTS_TELEMETRY, True),
            # insertTelemetryMakeFile lacks "global SYSDIC": never keyed (TCL bug).
            ("", self.iface.tlm_aliases, ("publisher", "subscriber"), _FLAGS_ALL_EVENTS_TELEMETRY, False),
        )
        for prefix, aliases, roles, flags, keyed_ok in kinds:
            topics = [
                _TopicFragments(
                    alias,
                    _gets(self.fragment(f"{prefix}{alias}", "Cpub")),
                    _gets(self.fragment(f"{prefix}{alias}", "Csub")),
                )
                for alias in aliases
            ]
            pflags = self.keyed_flags(flags, self.iface.keyed and keyed_ok)
            for role in roles:
                name = f"sacpp_{self.subsys}_all_{role}"
                src = self.render(f"all_{role}.cpp.j2", f"{self.src_rel}/{name}.cpp", topics=topics)
                self.add(name, src, self.src_rel, pflags, "test")

    # ................................................. telemetry samples
    def pubsub_examples(self) -> None:
        """modpubsubexamples + the sed edits of makesalcode, per telemetry topic."""
        templates = self.config.code_templates_dir
        flags = self.keyed_flags(_FLAGS_SAMPLES)
        for name in sorted(self.iface.tlm_aliases):
            topic_id = f"{self.subsys}_{name}"
            out_dir = f"{topic_id}/cpp/standalone"
            for role, marker, kind in (
                ("Publisher", "// INSERT_SAL_PUBC", "Cpub"),
                ("Subscriber", "// INSERT_SAL_SUBC", "Csub"),
            ):
                lines: list[str] = []
                for rec in _gets((templates / f"SALKafkaData{role}.cpp.template").read_text()):
                    lines.append(rec)
                    if rec.startswith(marker):
                        lines += _gets(self.fragment(name, kind))
                text = _puts(lines)
                for old, new in (
                    ("SALTopic", name),
                    ("SALNAMESTRING", topic_id),
                    ("SALSTRUCTSTRING", topic_id),
                    ("SALData", self.subsys),
                ):
                    text = text.replace(old, new)
                src = self.write(f"{topic_id}/cpp/src/{topic_id}Data{role}.cpp", text)
                # Makefile.sacpp_<id>_{pub,sub}: BIN = sacpp_<subsys>_{pub,sub},
                # i.e. the same executable name in every topic directory.
                exe = f"sacpp_{self.subsys}_{'pub' if role == 'Publisher' else 'sub'}"
                self.add(exe, src, out_dir, flags, "sample")

    # ................................................. salobj interop test
    def salobj_tests(self) -> None:
        """salcpptestgen: copy sacpp_TestWithSalobj*.cpp for the Test CSC."""
        if self.subsys != "Test":
            return
        for name in ("sacpp_TestWithSalobj", "sacpp_TestWithSalobjTarget"):
            data = (self.config.code_templates_dir / f"{name}.cpp").read_bytes()
            path = self.work / self.src_rel / f"{name}.cpp"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            self.add(name, f"{self.src_rel}/{name}.cpp", self.src_rel, list(_FLAGS_SALOBJ), "test")


def generate_test_programs(
    config: Config, sysdict: SystemDictionary, iface: Interface, fragments: Fragments
) -> list[CppProgram]:
    """Write the test/sample program sources; return what CMake must build.

    Programs are returned in a fixed order: per command tests, per event
    tests (both in XML order), the single file command/event/telemetry tests,
    the per telemetry topic publisher/subscriber samples (sorted by topic) and,
    for ``Test``, the salobj interoperability programs.
    """
    gen = _Generator(config, iface, fragments)
    gen.command_tests()
    gen.event_tests()
    gen.single_file_tests()
    gen.pubsub_examples()
    gen.salobj_tests()
    return gen.programs
