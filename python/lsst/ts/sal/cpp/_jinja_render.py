"""Jinja2 environment for the C++ library templates (templates/cpp/lib)."""
from pathlib import Path

import jinja2

__all__ = ["JinjaRender", "set_directory"]

class JinjaRender:
    """
    Jinja2 render. Creates environment and re-use it to render next files.

    Parameters
    ----------
    directory : Path
        Directory where Jinja2 templates are stored.
    """
    def __new__(cls) -> "JinjaRender":
        if not hasattr(cls, "instance"):
            cls.instance = super().__new__(cls)
            cls.instance._environment = None
        return cls.instance

    def set_directory(self, directory: Path) -> None:
        self._environment = jinja2.Environment(
                loader=jinja2.FileSystemLoader(directory),
                keep_trailing_newline=True,
                trim_blocks=True,
                lstrip_blocks=True,
                undefined=jinja2.StrictUndefined,
                autoescape=False,
            )


    def render(self, template: str, **context: object) -> str:
        assert self._environment is not None, "Render method of JinjaRender callede before Jinja directory was set"
        return self._environment.get_template(template).render(**context)
