"""Avro C++ type support (port of the cpp branch of ``salavrogen``).

Every topic schema is flattened (``["null", T]`` unions -> ``T``) into
``<subsys>/cpp/flat/`` and turned into ``<subsys>/cpp/src/<topic>.hh`` by the
external ``avrogencpp`` tool.
"""

from __future__ import annotations

import functools
import importlib.util
import json
import re
import shutil
import subprocess
from pathlib import Path
from types import ModuleType

from ..config import Config
from ..log import SalGenError, stdlog

__all__ = ["topic_schemas", "generate_avro_cpp"]


@functools.cache
def _flattener(scripts_dir: Path) -> ModuleType:
    """Import lsstsal/scripts/flatten_avro_unions.py (shared with the TCL tools)."""
    path = scripts_dir / "flatten_avro_unions.py"
    spec = importlib.util.spec_from_file_location("salgen_flatten_avro_unions", path)
    if spec is None or spec.loader is None:
        raise SalGenError(f"Cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def topic_schemas(config: Config, subsys: str) -> list[Path]:
    """Topic schemas of *subsys*, without the enum and hash table files."""
    result = []
    for path in sorted((config.avro_templates / subsys).glob(f"{subsys}_*.json")):
        parts = re.split(r"[._]", path.name)
        if len(parts) > 2 and parts[2] == "enums":
            continue
        if path.name == f"{subsys}_hash_table.json":
            continue
        result.append(path)
    return result


def flatten_schema_file(config: Config, src: Path, dest: Path) -> None:
    flattener = _flattener(config.scripts_dir)
    schema = json.loads(src.read_text())
    try:
        flattener.flatten_schema(schema)
    except SystemExit as err:
        raise SalGenError(f"Cannot flatten {src}: {err}")
    with dest.open("w") as out:
        json.dump(schema, out, indent=4)


def run_avrogencpp(schema: Path, header: Path, namespace: str) -> None:
    exe = shutil.which("avrogencpp")
    if exe is None:
        raise SalGenError("avrogencpp not found in PATH")
    res = subprocess.run(
        [exe, "-i", str(schema), "-o", str(header), "-n", namespace],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0 or res.stderr:
        raise SalGenError(f"avrogencpp failed for {schema}:\n{res.stdout}{res.stderr}")


def generate_avro_cpp(config: Config, subsys: str) -> list[Path]:
    """Flatten the schemas and generate the avrogencpp headers; return them."""
    stdlog(f"Generating cpp type support for {subsys}")
    flat_dir = config.work_dir / subsys / "cpp" / "flat"
    src_dir = config.work_dir / subsys / "cpp" / "src"
    flat_dir.mkdir(parents=True, exist_ok=True)
    src_dir.mkdir(parents=True, exist_ok=True)
    headers = []
    for schema in topic_schemas(config, subsys):
        stdlog(f"Processing {schema}")
        flat = flat_dir / schema.name
        flatten_schema_file(config, schema, flat)
        header = src_dir / f"{schema.stem}.hh"
        run_avrogencpp(flat, header, subsys)
        headers.append(header)
    return headers
