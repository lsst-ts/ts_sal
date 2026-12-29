"""Helpers shared by the Java (``sal java``) and ``maven`` steps."""

from __future__ import annotations

import functools
from pathlib import Path

import jinja2

from ..config import Config
from ..log import stdlog
from ..model import Interface

__all__ = ["render", "check_topic_types", "substitute", "touch"]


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


def render(config: Config, name: str, **context: object) -> str:
    """Render ``templates/java/<name>``."""
    return _environment(config.jinja_dir / "java").get_template(name).render(**context)


def check_topic_types(iface: Interface) -> None:
    """Print the warnings checkTopicTypes (gensalcodesKafka.tcl) emits.

    The TCL proc also (re)loaded the topic definitions; that is what
    :class:`Interface` already holds, so only the log output remains.
    """
    for present, kind, bar in (
        (iface.has_commands, "Command", "=" * 65),
        (iface.has_events, "Event", "=" * 65),
        (iface.has_telemetry, "Telemetry", "=" * 67),
    ):
        if not present:
            stdlog(bar)
            stdlog(f"WARNING : No {kind} definitions found for {iface.subsys}")
            stdlog(bar)


def substitute(text: str, *pairs: tuple[str, str]) -> str:
    """Apply literal ``s/old/new/g`` substitutions in order (the TCL sed calls)."""
    for old, new in pairs:
        text = text.replace(old, new)
    return text


def touch(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()
