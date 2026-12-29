"""``maven`` step: Maven project for the Java SAL API.

Port of the ``if { $OPTIONS(maven) }`` block of ``salgeneratorKafka`` and of
``mavenize``/``generateSchemaSupport`` (mavenizeKafka.tcl). ``mavenunittests``
and the gen*testsjava*.tcl generators are never called by the TCL and are not
ported.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from .config import Config
from .javagen import check_topic_types, render
from .log import stdlog
from .model import Interface
from .sysdict import SystemDictionary

__all__ = ["run_maven", "maven_release", "mavenize"]

MVN_COMMAND = ["mvn", "--no-transfer-progress", "-Dmaven.javadoc.skip=true", "-DskipTests", "install"]


def maven_release(config: Config) -> str:
    """``mvnrelease``: ``<xml>_<sal><rel>`` with ``-suffixes`` stripped.

    Note the release suffix is appended without a separator, as in the TCL.
    """
    xml = config.xml_version.split("-")[0]
    sal = config.sal_version.split("-")[0]
    return f"{xml}_{sal}{config.rel_version}"


def run_maven(config: Config, sysdict: SystemDictionary, iface: Interface) -> None:
    subsys = iface.subsys
    release = maven_release(config)
    check_topic_types(iface)
    stdlog(f"Creating maven directories maven/{subsys}-{release}")
    project = config.work_dir / "maven" / f"{subsys}-{release}"
    error = ""
    try:
        mavenize(config, iface, release)
    except OSError as err:
        error = str(err)
    # mavenize's (empty) result and error message
    stdlog("")
    print(error, file=sys.stderr, flush=True)
    stdlog("Running maven install")
    _run_mvn(project)
    stdlog(f"Using version {release} for the maven project")


def mavenize(config: Config, iface: Interface, release: str) -> Path:
    """Create the POM and directory structure; returns the project dir."""
    subsys = iface.subsys
    work = config.work_dir
    maven = work / "maven"
    project = maven / f"{subsys}-{release}"
    (project / "src" / "main" / "java" / "org" / "lsst" / "sal" / subsys).mkdir(parents=True, exist_ok=True)
    (project / "src" / "test" / "java").mkdir(parents=True, exist_ok=True)
    xml_dir = project / "src" / "main" / "resources" / "xml"
    xml_dir.mkdir(parents=True, exist_ok=True)
    for xml in sorted((config.sal_interfaces_dir / subsys).glob(f"{subsys}_*.xml")):
        shutil.copy(xml, xml_dir / xml.name)
    shutil.copy(work / f"{subsys}_Generics.xml", xml_dir / f"{subsys}_Generics.xml")

    # TCL: ln -sf <project> maven/<subsys>. Unlike ln (which, on a re-run,
    # follows the existing link and creates <project>/<project-name>), the
    # link itself is replaced.
    link = maven / subsys
    if link.is_symlink() or link.is_file():
        link.unlink()
    if not link.exists():
        link.symlink_to(project)

    (project / "pom.xml").write_text(
        render(config, "pom.xml.j2", subsys=subsys, mvnrelease=release, avro_release=config.avro_release)
    )
    (maven / "libs").mkdir(parents=True, exist_ok=True)
    generate_schema_support(config, iface, project)
    return project


def generate_schema_support(config: Config, iface: Interface, project: Path) -> None:
    """Copy the Avro schemas into the project and write xml_version.json.

    All schemas (including ``hash_table``; the TCL exclusion compared against
    ``<subsys>_hash_table.json`` and never matched) go to
    ``src/main/resources/avro``; all but the ``*_enums`` ones also to
    ``src/main/avro``.
    """
    subsys = iface.subsys
    avro_dir = project / "src" / "main" / "avro"
    res_dir = project / "src" / "main" / "resources" / "avro"
    avro_dir.mkdir(parents=True, exist_ok=True)
    res_dir.mkdir(parents=True, exist_ok=True)
    for schema in sorted((config.avro_templates / subsys).glob(f"{subsys}_*.json")):
        name = schema.stem
        shutil.copy(schema, res_dir / f"{name}.avsc")
        if name.split("_")[-1] != "enums":
            shutil.copy(schema, avro_dir / f"{name}.avsc")
    (project / "src" / "main" / "resources" / "xml_version.json").write_text(
        render(config, "xml_version.json.j2", xml_version=config.xml_version.split("-")[0])
    )


def _run_mvn(project: Path) -> None:
    """Run ``mvn install``; failure (including a missing mvn) is only logged."""
    if not project.is_dir():
        print(f"cannot run mvn: {project} does not exist", file=sys.stderr, flush=True)
        return
    try:
        res = subprocess.run(MVN_COMMAND, cwd=project, capture_output=True, text=True, env=os.environ.copy())
    except OSError as err:
        stdlog("")
        msg = "no such file or directory" if isinstance(err, FileNotFoundError) else str(err)
        print(f'couldn\'t execute "mvn": {msg}', file=sys.stderr, flush=True)
        return
    stdlog(res.stdout.rstrip("\n"))
    if res.returncode != 0 or res.stderr:
        print(res.stderr.rstrip("\n"), file=sys.stderr, flush=True)
