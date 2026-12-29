"""Jinja2 environment for the C++ library templates (templates/cpp/lib)."""

from __future__ import annotations

import functools
from pathlib import Path

import jinja2

__all__ = ["render"]

_TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates" / "cpp" / "lib"


@functools.cache
def _environment() -> jinja2.Environment:
    return jinja2.Environment(
        loader=jinja2.FileSystemLoader(_TEMPLATE_DIR),
        keep_trailing_newline=True,
        trim_blocks=True,
        lstrip_blocks=True,
        undefined=jinja2.StrictUndefined,
        autoescape=False,
    )


def render(template: str, **context: object) -> str:
    return _environment().get_template(template).render(**context)
