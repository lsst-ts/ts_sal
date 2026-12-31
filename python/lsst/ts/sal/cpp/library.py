"""SAL_<subsys>.h / SAL_<subsys>.cpp (port of the cpp branch of ``addSALKAFKAtypes``).

The legacy text templates ``SALKAFKA.h.template``, ``SALKAFKA.cpp.template``
and ``SALKAFKA.cpp-cmd.template`` are copied with the generated per topic,
per command and per event code inserted at their ``// INSERT ...`` markers;
finally ``SALData`` is replaced by the subsystem name everywhere (the TCL did
this with ``sed`` on the finished files) and ``SALResponse`` by the ackcmd
type.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path

from ..config import Config
from ..cpptypes import Fragments
from ..log import SalGenError, stdlog
from ..model import Interface, avro_namespace
from ..validate import topic_url
from ..jinja_render import JinjaRender

__all__ = ["LibraryContext", "generate_library_sources", "tcl_lines"]

# Topic names that never get putSample/getSample code (insertcfragments).
_NO_SAMPLE_CODE = ("command", "ackcmd", "logevent", "notused")


def tcl_lines(text: str) -> list[str]:
    """Lines as read by a TCL ``gets`` loop (no phantom last empty line)."""
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return lines


def _join(lines: list[str]) -> str:
    return "".join(line + "\n" for line in lines)


@dataclasses.dataclass
class LibraryContext:
    """Everything the SAL_<subsys> templates need."""

    config: Config
    iface: Interface
    fragments: Fragments

    @property
    def base(self) -> str:
        return self.iface.subsys

    @property
    def active_topics(self) -> list[str]:
        return self.iface.active_topics()

    def short_revcode(self, name: str) -> str:
        return self.iface.revcode(f"{self.base}_{name}", short=True)

    def trimmed_revcode(self, name: str) -> str:
        return self.short_revcode(name).strip("_")

    def frag(self, name: str) -> dict[str, str]:
        return self.fragments[name]


# ---------------------------------------------------------------- snippets
def reader_fragment(base: str, name: str) -> str:
    return JinjaRender().render("reader.cpp.j2", base=base, name=name)


def writer_fragment(ack: bool = False) -> str:
    return JinjaRender().render("writer.cpp.j2", ack=ack, instance="ackdata" if ack else "Instance")


# ------------------------------------------------------------------ header
def _topic_includes(ctx: LibraryContext, src_dir: Path) -> list[str]:
    lines = [f'  #include "{ctx.base}_{name}.hh"' for name in ctx.active_topics]
    enums = ctx.config.work_dir / f"SAL_{ctx.base}_enums.h"
    if enums.exists():
        wrapped = [f"#ifndef AVRO_{ctx.base}_ENUMS", f"#define AVRO_{ctx.base}_ENUMS", f"namespace {ctx.base} {{"]
        wrapped += tcl_lines(enums.read_text())
        wrapped += ["}", "#endif"]
        (src_dir / f"SAL_{ctx.base}_enums.h").write_text(_join(wrapped))
        lines.append(f'  #include "SAL_{ctx.base}_enums.h"')
    return lines


def _header_declarations(ctx: LibraryContext) -> str:
    base = ctx.base
    parts = [JinjaRender().render("topic.h.j2", base=base, name=name) for name in ctx.active_topics]
    stdlog("Generate command alias support for include")
    for alias in ctx.iface.cmd_aliases:
        if alias in ctx.iface.commands:
            parts.append(JinjaRender().render("command.h.j2", i=alias, turl=topic_url(base, alias)))
    if ctx.iface.evt_aliases:
        stdlog("Generate event alias support for include")
    for alias in ctx.iface.evt_aliases:
        if alias in ctx.iface.events:
            parts.append(JinjaRender().render("event.h.j2", i=alias, turl=topic_url(base, alias)))
    return "".join(parts)


def render_header(ctx: LibraryContext, src_dir: Path) -> str:
    """SAL_<subsys>.h before the SALData substitution."""
    template = tcl_lines((ctx.config.code_templates_dir / "SALKAFKA.h.template").read_text())
    out: list[str] = []
    lines = iter(template)
    rec = ""
    # Same loop structure as the TCL: the marker lines are copied too.
    while rec[:22] != "// INSERT TYPE SUPPORT":
        if rec[:23] == "// INSERT TYPE INCLUDES":
            rec = next(lines)
            out.append(rec)
            out += _topic_includes(ctx, src_dir)
        else:
            rec = next(lines)
            out.append(rec)
    return _join(out) + _header_declarations(ctx) + _join(list(lines))


# -------------------------------------------------------------------- code
def _support_code(ctx: LibraryContext) -> str:
    topics = [
        {"name": name, "kind": name.split("_")[0], "revcode": ctx.short_revcode(name)}
        for name in ctx.active_topics
    ]
    groups: dict[str, list[str]] = {"command": [], "logevent": [], "telemetry": []}
    for name in ctx.active_topics:
        kind = name.split("_")[0]
        if kind == "ackcmd":
            continue
        if kind in ("command", "logevent"):
            groups[kind].append("_".join(name.split("_")[1:]))
        else:
            groups["telemetry"].append(name)
    cfg = ctx.config
    return JinjaRender().render(
        "support.cpp.j2",
        base=ctx.base,
        topics=topics,
        avro_ns=avro_namespace(cfg),
        sal_version=cfg.sal_version,
        xml_version=cfg.xml_version,
        avro_release=cfg.avro_release,
        commands=groups["command"],
        events=groups["logevent"],
        telemetry=groups["telemetry"],
    )


def _topic_code(ctx: LibraryContext, name: str) -> str:
    if name in _NO_SAMPLE_CODE:
        return ""
    return JinjaRender().render(
        "topic.cpp.j2",
        base=ctx.base,
        name=name,
        revcode=ctx.trimmed_revcode(name),
        frag=ctx.frag(name),
        writer=writer_fragment(),
        reader=reader_fragment(ctx.base, name),
        is_command=name.split("_")[0] == "command",
    )


def _generic_command_code(ctx: LibraryContext) -> str:
    """addgenericcmdcode: SALKAFKA.cpp-cmd.template (LOVE gets only a part)."""
    lines = tcl_lines((ctx.config.code_templates_dir / "SALKAFKA.cpp-cmd.template").read_text())
    if ctx.base == "LOVE" and "// NOT FOR LOVE CSC" in lines:
        lines = lines[: lines.index("// NOT FOR LOVE CSC")]
    return _join(lines)


def _command_code(ctx: LibraryContext) -> str:
    stdlog("Generate command alias support for cpp")
    parts = [_generic_command_code(ctx)]
    ackrevcode = ctx.trimmed_revcode("ackcmd")
    snippets = {
        "writer": writer_fragment(),
        "writer_ack": writer_fragment(ack=True),
        "reader_ackcmd": reader_fragment("SALData", "ackcmd"),
    }
    for alias in ctx.iface.cmd_aliases:
        if alias not in ctx.iface.commands:
            continue
        name = f"command_{alias}"
        stdlog(f"\t: command alias = {alias} , revcode = {ctx.short_revcode(name)}")
        parts.append(
            JinjaRender().render(
                "command.cpp.j2",
                i=alias,
                subsys=ctx.base,
                revcode=ctx.trimmed_revcode(name),
                ackrevcode=ackrevcode,
                frag=ctx.frag(name),
                reader_cmd=reader_fragment("SALData", name),
                **snippets,
            )
        )
    return "".join(parts)


def _event_code(ctx: LibraryContext) -> str:
    parts = []
    for alias in ctx.iface.evt_aliases:
        if alias in ctx.iface.events:
            parts.append(JinjaRender().render("event.cpp.j2", i=alias))
    return "".join(parts)


def render_code(ctx: LibraryContext) -> str:
    """SAL_<subsys>.cpp before the SALData/SALResponse substitution."""
    template = tcl_lines((ctx.config.code_templates_dir / "SALKAFKA.cpp.template").read_text())

    out: list[str] = []
    for rec in template:
        if rec[:22] == "// INSERT TYPE SUPPORT":
            out.append(_support_code(ctx))
            out += [_topic_code(ctx, name) for name in ctx.active_topics]
            out.append(_command_code(ctx))
            out.append(_event_code(ctx))
        else:
            out.append(rec + "\n")
    return "".join(out)


def actors_header(ctx: LibraryContext) -> str:
    return _join(
        f"#define SAL__{ctx.base}_{name}_ACTOR  {idx}" for idx, name in enumerate(ctx.active_topics)
    )


def generate_library_sources(config: Config, iface: Interface, fragments: Fragments) -> Path:
    """Write SAL_<subsys>.{h,cpp}, SAL_<subsys>_actors.h and SAL_<subsys>_enums.h."""
    ctx = LibraryContext(config, iface, fragments)
    base = ctx.base
    if f"{base}_ackcmd" not in iface.revcodes:
        # The TCL generator always emitted the command support code and
        # failed half way through when there was no ackcmd topic.
        raise SalGenError(f"{base} has no ackcmd topic - C++ API requires at least one command")
    src_dir = config.work_dir / base / "cpp" / "src"
    src_dir.mkdir(parents=True, exist_ok=True)
    stdlog(f"Configuring {base}/cpp/src/SAL_{base}.cpp")

    header = render_header(ctx, src_dir)
    (src_dir / f"SAL_{base}_actors.h").write_text(actors_header(ctx))
    code = render_code(ctx)

    # TCL: sed -e 's/SALData/<base>/g' on both files, then SALResponse in the .cpp
    # (CMD_ALIASES(<base>) always existed after checkTopicTypes).
    header = header.replace("SALData", base)
    code = code.replace("SALData", base)
    code = code.replace("SALResponse", f"{base}::ackcmd{ctx.short_revcode('ackcmd')}")
    (src_dir / f"SAL_{base}.h").write_text(header)
    (src_dir / f"SAL_{base}.cpp").write_text(code)
    return src_dir
