"""``apidoc`` step: Doxygen/Sphinx API documentation of the generated C++ API.

Port of ``apiDocumentationKafka.tcl`` plus the ``apidoc`` block of
``salgeneratorKafka``. For every subsystem a CMake project is assembled in
``$SAL_WORK_DIR/docbuild_<subsys>`` from the ``SALDocument_*`` tarballs and the
generated C++ sources, built with ``cmake3``/``make`` and the resulting Sphinx
HTML moved to ``$TS_SAL_DIR/doc/_build/html/apiDocumentation/SAL_<subsys>``.

With ``upload`` the collected HTML is committed to the ts_sal_apidoc
repository instead (work directory ``docbuild_upload``).

Progress goes to ``$SAL_WORK_DIR/docbuild_<subsys>.log`` (the TCL used
``/tmp/docbuild_<subsys>.log``); it is echoed once the subsystem is done.
"""

from __future__ import annotations

import shutil
import tarfile
from pathlib import Path

from .config import Config
from .log import is_verbose, stdlog
from .sysdict import SystemDictionary
from .tools.common import render, replace_in_file, run_logged

__all__ = ["run_apidoc", "build_docs", "upload_docs", "APIDOC_REPO"]

APIDOC_REPO = "ssh://git@github.com/lsst-ts/ts_sal_apidoc"
# The TCL hard-coded cmake3 (the CentOS 7 name of CMake 3).
CMAKE = "cmake3"


class DocBuildError(Exception):
    """Aborts the documentation build (TCL: an uncaught ``exec`` error)."""


class _Progress:
    """The ``fprogress`` log file plus the tool output the TCL put to stdout."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.output: list[str] = []
        path.write_text("")

    def __call__(self, msg: str) -> None:
        with self.path.open("a") as fout:
            fout.write(msg + "\n")

    def lines(self) -> list[str]:
        return self.path.read_text().splitlines()


def run_apidoc(config: Config, sysdict: SystemDictionary, subsystems: list[str], upload: bool = False) -> None:
    """Build (or, with *upload*, publish) the API documentation."""
    targets = ["upload"] if upload else subsystems
    for csc in targets:
        if csc != "upload":
            stdlog(f"Building API documentation for {csc} subsystem")
        progress = _Progress(config.work_dir / f"docbuild_{csc}.log")
        progress("SAL apidoc - Initializing")
        docbuild = config.work_dir / f"docbuild_{csc}"
        (docbuild / "cmake").mkdir(parents=True, exist_ok=True)
        (docbuild / "apiDocumentation").mkdir(parents=True, exist_ok=True)
        try:
            if csc == "upload":
                upload_docs(config, sysdict, docbuild, progress)
            else:
                build_docs(config, sysdict, csc, docbuild, progress)
            progress("SAL apidoc - All done")
            if is_verbose():
                for line in progress.output:
                    stdlog(line)
        except DocBuildError as err:
            for line in progress.output:
                stdlog(line)
            stdlog(str(err))
        for line in progress.lines():
            stdlog(line)


def _copy(src: Path, dest_dir: Path) -> None:
    try:
        shutil.copy(src, dest_dir / src.name)
    except OSError as err:
        raise DocBuildError(f"cp: cannot copy {src}: {err.strerror}")


def _glob(directory: Path, pattern: str) -> list[Path]:
    found = sorted(directory.glob(pattern))
    if not found:
        raise DocBuildError(f'no files matched glob pattern "{directory}/{pattern}"')
    return found


def _extract(tarball: Path, dest: Path) -> None:
    with tarfile.open(tarball) as tar:
        tar.extractall(dest, filter="data")


def doxygen_structs(header: Path) -> list[str]:
    """Struct names declared in ``SAL_<subsys>C.h``, as the TCL grep found them."""
    lines = sorted(line for line in header.read_text().splitlines() if "struct" in line)
    return [line.strip("{").split()[1] for line in lines]


def build_docs(
    config: Config, sysdict: SystemDictionary, csc: str, docbuild: Path, progress: _Progress
) -> None:
    """Assemble and build the documentation project of one subsystem."""
    name = f"SAL_{csc}"
    cpp = "cpp" in sysdict[csc].runtime_languages
    scripts = config.scripts_dir
    api_html = config.ts_sal_dir / "doc" / "_build" / "html" / "apiDocumentation"

    progress(f"SAL apidoc - Processing {csc}")
    for stale in (
        "CMakeFiles",
        "cmake_install.cmake",
        "CMakeDoxyfile.in",
        "CMakeDoxygenDefaults.cmake",
        "doxygen",
        "sphinx",
        "docs",
        name,
    ):
        _remove(docbuild / stale)
    _remove(api_html / name)
    sal_dir = docbuild / name
    sal_dir.mkdir(parents=True)

    (docbuild / "CMakeLists.txt").write_text(render("apidoc/CMakeLists.txt.j2", name=name, cpp=cpp))
    _extract(scripts / "SALDocument_docs_req", docbuild)

    if cpp:
        progress("SAL apidoc - Preparing C++")
        _extract(scripts / "SALDocument_cpp_reqKafka", sal_dir)
        _copy(config.templates_dir / "SAL_defines.h", sal_dir)
        src = config.work_dir / csc / "cpp" / "src"
        for fname in (f"{name}.cpp", f"{name}.h", f"{name}_actors.h", f"{name}C.h"):
            _copy(src / fname, sal_dir)
        for pattern in ("*.cpp", "*.h", "*.hh"):
            for path in _glob(src, pattern):
                _copy(path, sal_dir)

    progress("SAL apidoc - Generating sphinx input")
    if cpp:
        (sal_dir / "CMakeLists.txt").write_text(render("apidoc/lib_CMakeLists.txt.j2", name=name))
    for fname in ("docs/CMakeLists.txt", "docs/conf.py", "CMakeLists.txt"):
        replace_in_file(docbuild / fname, "SALDocument", name)

    structs = doxygen_structs(sal_dir / f"{name}C.h") if cpp else []
    (docbuild / "docs" / "index.rst").write_text(
        render("apidoc/index.rst.j2", name=name, cpp=cpp, structs=structs)
    )

    progress(f"SAL apidoc - Building {csc} API documentation")
    res = run_logged([CMAKE, "."], cwd=docbuild)
    if not res:
        progress.output.append(res.output)
    doxyfile = docbuild / "docs" / "Doxyfile.in"
    replace_in_file(doxyfile, "WARN_IF_UNDOCUMENTED   = YES", "WARN_IF_UNDOCUMENTED   = NO")
    replace_in_file(doxyfile, "GENERATE_LATEX         = YES", "GENERATE_LATEX         = NO")
    res = run_logged(["make"], cwd=docbuild)
    if not res:
        progress.output.append(res.output)
    progress("SAL apidoc - Build complete")

    api_html.mkdir(parents=True, exist_ok=True)
    sphinx = docbuild / "docs" / "sphinx"
    if not sphinx.is_dir():
        raise DocBuildError(f"mv: cannot move '{sphinx}': documentation was not built")
    shutil.move(sphinx, api_html / name)


def upload_docs(config: Config, sysdict: SystemDictionary, docbuild: Path, progress: _Progress) -> None:
    """Commit ``$TS_SAL_DIR/doc/_build`` to ts_sal_apidoc and push it."""
    repo = docbuild / "ts_sal_apidoc"
    _remove(repo)
    res = run_logged(["git", "clone", "-q", APIDOC_REPO], cwd=docbuild)
    if not res:
        progress(res.output)
    if not repo.is_dir():
        raise DocBuildError(f"couldn't change working directory to \"{repo}\": no such file or directory")
    _remove(repo / "doc" / "_build")
    (repo / "doc").mkdir(exist_ok=True)
    shutil.copytree(config.ts_sal_dir / "doc" / "_build", repo / "doc" / "_build", symlinks=True)

    progress("SAL apidoc - Rebuilding CSC index")
    systems = [(name, sysdict[name].description or "N/A") for name in sysdict.systems]
    (repo / "doc" / "sal-apis.rst").write_text(render("apidoc/sal-apis.rst.j2", systems=systems))

    progress("SAL apidoc - Uploading to ts_sal_apidoc")
    res = run_logged(["git", "add", "--all", "."], cwd=repo)
    if not res:
        progress(res.output)
    res = run_logged(["git", "commit", "-m", "CI update"], cwd=repo)
    if not res:
        # TCL: an exit status error ("... exited abnormally") shows two lines only
        progress("\n".join(res.output.split("\n")[:2]))
    res = run_logged(["git", "push", "--no-progress", "--all"], cwd=repo)
    if not res:
        progress(res.output)


def _remove(path: Path) -> None:
    """``rm -fr path``."""
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    elif path.exists() or path.is_symlink():
        path.unlink()
