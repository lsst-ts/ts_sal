"""Helpers shared by the packaging steps (apidoc, rpm) and the bin/ tools.

The TCL scripts shelled out to ``cp``, ``mkdir``, ``find``, ``tar`` and
``perl``. The replacements here keep the observable behaviour that matters
for the generated files - in particular the *order* in which ``find`` lists
files, which ends up verbatim in RPM spec ``%files`` sections.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tarfile
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import jinja2

from ..log import trace

__all__ = [
    "render",
    "copy_asset",
    "copy_tree",
    "find_files",
    "readdir_glob",
    "make_tarball",
    "replace_in_file",
    "run_logged",
    "CommandResult",
]

_TEMPLATES = Path(__file__).resolve().parent.parent / "templates"


def _jinja_env() -> jinja2.Environment:
    return jinja2.Environment(
        loader=jinja2.FileSystemLoader(_TEMPLATES),
        keep_trailing_newline=True,
        trim_blocks=True,
        lstrip_blocks=True,
        undefined=jinja2.StrictUndefined,
        autoescape=False,
    )


def render(template: str, **context: Any) -> str:
    """Render ``templates/<template>`` with *context*."""
    return _jinja_env().get_template(template).render(**context)


def readdir_glob(directory: Path, suffix: str = "", prefix: str = "") -> list[Path]:
    """Entries of *directory* matching ``prefix*suffix`` in readdir order.

    Mirrors TCL ``glob``, which does not sort its result.
    """
    if not directory.is_dir():
        return []
    with os.scandir(directory) as it:
        return [
            Path(e.path)
            for e in it
            if e.name.startswith(prefix) and e.name.endswith(suffix) and not e.name.startswith(".")
        ]


def _inode_sorted(directory: Path) -> list[os.DirEntry[str]]:
    # GNU cp reads a whole directory and copies it in inode order
    # (gnulib savedir SAVEDIR_SORT_FASTREAD).
    with os.scandir(directory) as it:
        return sorted(it, key=lambda e: e.inode())


def copy_tree(src: Path, dst: Path) -> None:
    """``cp -r src dst`` where *dst* does not exist yet (copy order as cp)."""
    if src.is_symlink() or not src.is_dir():
        shutil.copy2(src, dst, follow_symlinks=False)
        return
    dst.mkdir()
    for entry in _inode_sorted(src):
        copy_tree(Path(entry.path), dst / entry.name)
    shutil.copystat(src, dst)


def copy_asset(asset: Path, dest: Path, *, missing_prefix: str = "Missing asset for RPM - ") -> bool:
    """Port of TCL ``copyasset``: ``cp -r asset dest`` or report the missing asset.

    *dest* may be a directory (the file keeps its name) or a full target path.
    """
    trace(f"copyasset for {asset} {dest}")
    if not (asset.exists() or asset.is_symlink()):
        print(f"{missing_prefix}{asset}", flush=True)
        return False
    target = dest / asset.name if dest.is_dir() else dest
    if asset.is_dir() and not asset.is_symlink():
        copy_tree(asset, target)
    else:
        shutil.copy(asset, target)
    return True


def find_files(root: Path) -> Iterator[str]:
    """Like ``cd root; find . -type f -print``: pre-order, readdir order."""

    def walk(directory: Path, rel: str) -> Iterator[str]:
        with os.scandir(directory) as it:
            entries = list(it)
        for entry in entries:
            path = f"{rel}/{entry.name}"
            if entry.is_file(follow_symlinks=False):
                yield path
            elif entry.is_dir(follow_symlinks=False):
                yield from walk(Path(entry.path), path)

    yield from walk(root, ".")


def make_tarball(tarball: Path, base: Path, name: str) -> list[str]:
    """``cd base; tar czf tarball name`` (members in readdir order).

    Returns the member names, like the ``v`` flag would print them.
    """
    members: list[str] = []

    def add(rel: str, tar: tarfile.TarFile) -> None:
        path = base / rel
        info = tar.gettarinfo(str(path), arcname=rel)
        if info.isdir():
            info.name = rel
            tar.addfile(info)
            members.append(rel + "/")
            with os.scandir(path) as it:
                children = [e.name for e in it]
            for child in children:
                add(f"{rel}/{child}", tar)
        elif info.isreg():
            with path.open("rb") as fobj:
                tar.addfile(info, fobj)
            members.append(rel)
        else:
            tar.addfile(info)
            members.append(rel)

    tarball.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(tarball, "w:gz", format=tarfile.GNU_FORMAT) as tar:
        add(name, tar)
    return members


def replace_in_file(path: Path, old: str, new: str) -> None:
    """``perl -pi -e 's/old/new/g' path`` for a literal *old* (bytes kept as is)."""
    data = path.read_bytes()
    path.write_bytes(data.replace(old.encode(), new.encode()))


class CommandResult:
    """Outcome of an external command run via :func:`run_logged`."""

    def __init__(self, ok: bool, output: str) -> None:
        self.ok = ok
        self.output = output

    def __bool__(self) -> bool:
        return self.ok


def run_logged(
    cmd: Sequence[str | os.PathLike[str]],
    *,
    cwd: Path | None = None,
    log: Path | None = None,
    env: dict[str, str] | None = None,
) -> CommandResult:
    """Run *cmd*, never raising for a failing or missing program.

    stdout and stderr are merged (and written to *log* when given). A
    missing executable is reported the way TCL ``exec`` did.
    """
    try:
        res = subprocess.run(
            [str(c) for c in cmd],
            cwd=cwd,
            env=None if env is None else {**os.environ, **env},
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
        )
        output, ok = res.stdout, res.returncode == 0
    except FileNotFoundError:
        output, ok = f'couldn\'t execute "{cmd[0]}": no such file or directory\n', False
    if log is not None:
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("a") as fout:
            fout.write(output)
    return CommandResult(ok, output.rstrip("\n"))
