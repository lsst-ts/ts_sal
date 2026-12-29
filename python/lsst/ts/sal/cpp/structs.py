"""Topic structures as seen by the C++ generator.

The TCL generator did not use the XML model for the C++ data structures; it
re-read the ``<subsys>_<topic>.hh`` headers produced by ``avrogencpp`` and
classified every struct member with ``typejsontoc`` (managetypesKafka.tcl).
The classification has a few quirks that leak into the generated code, and
they are preserved here:

* ``std::vector<T >`` members get the type ``std::vector<T>``, which is never
  ``float``/``double``, so every non-boolean array is treated as an integer
  array (``sscanf`` format ``%d``);
* the ``long``/``short``/``byte`` flags are only set for the (never produced)
  avrogencpp types ``long``/``byte``, so ``int64_t`` scalars use ``%d`` too.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path

from ..log import SalGenError
from ..model import Interface

__all__ = ["FieldInfo", "TopicStruct", "parse_topic_structs", "classify_member"]


@dataclasses.dataclass
class FieldInfo:
    """One struct member (the TCL ``VPROPS`` array)."""

    name: str
    # Declaration written to SAL_<subsys>C.h / SAL_<subsys>LV.h
    declaration: str
    # First command line argument index used by the test programs.
    idx: int
    dim: int
    array: bool = False
    string: bool = False
    int: bool = False
    long: bool = False
    longlong: bool = False
    short: bool = False
    byte: bool = False
    boolean: bool = False
    double: bool = False
    float: bool = False


@dataclasses.dataclass
class TopicStruct:
    """A topic (``name`` without subsystem prefix) and its non-private members."""

    name: str
    fields: list[FieldInfo]

    @property
    def is_command(self) -> bool:
        return self.name.startswith("command_")


def _metadata_size(iface: Interface, topic: str, item: str) -> int:
    try:
        size = iface.metadata[topic].fields[item].size
    except KeyError:
        size = None
    if size is None:
        raise SalGenError(f"No size metadata for {topic}.{item}")
    return int(size)


def classify_member(rec: str, iface: Interface, topic: str, idx: int) -> FieldInfo:
    """Port of ``typejsontoc``: classify one ``.hh`` struct member line."""
    spl = rec.strip(" ;")
    words = spl.split()
    ctype = words[0]
    arrdim = ""
    array = spl[:11] == "std::vector"
    if array:
        name = words[2]
        ctype = f"{ctype}>"
        arrdim = "{0" + ",0" * (_metadata_size(iface, topic, name) - 1) + "}"
    else:
        name = words[1]
    dim = 1 if name == "salIndex" else _metadata_size(iface, topic, name)

    info = FieldInfo(name=name, declaration="", idx=idx, dim=dim, array=array)
    if ctype == "std::string":
        info.string = True
        info.dim = -1
        info.declaration = f"  std::string\t{name};"
        return info

    if ctype not in ("float", "double"):
        info.int = True
    info.double = ctype == "double"
    info.float = ctype == "float"
    info.byte = ctype == "byte"
    if ctype == "long":
        # TCL: "set VPROPS(long)" (no value) never set the long flag
        info.int = True
        info.longlong = True
    if ctype in ("boolean", "bool") or ctype.startswith("std::vector<bool"):
        info.boolean = True

    if info.boolean and not info.array:
        info.declaration = f"  bool\t{name}{arrdim};"
    else:
        info.declaration = f"  {ctype}\t{name}{arrdim};"
    return info


def _parse_struct(hh: Path, name: str, iface: Interface, topic: str) -> list[FieldInfo]:
    lines = iter(hh.read_text().splitlines())
    header = f"struct {name} {{"
    for rec in lines:
        if rec.strip() == header:
            break
    else:
        raise SalGenError(f"struct {name} not found in {hh}")

    fields: list[FieldInfo] = []
    argidx = 1
    end = f"{name}() :"
    for rec in lines:
        if rec.strip() == end:
            break
        words = rec.split()
        second = words[1] if len(words) > 1 else ""
        if second.split("_")[0] == "private" or (words and words[0] == "typedef"):
            continue
        info = classify_member(rec, iface, topic, argidx)
        fields.append(info)
        argidx += info.dim if info.array else 1
    else:
        raise SalGenError(f"End of struct {name} not found in {hh}")
    return fields


def parse_topic_structs(src_dir: Path, iface: Interface) -> list[TopicStruct]:
    """Read every ``<subsys>_*.hh`` in *src_dir* (sorted), except ackcmd."""
    subsys = iface.subsys
    result = []
    for hh in sorted(src_dir.glob(f"{subsys}_*.hh"), key=lambda p: p.name):
        name = "_".join(hh.stem.split("_")[1:])
        if name == "ackcmd":
            continue
        topic = f"{subsys}_{name}"
        result.append(TopicStruct(name, _parse_struct(hh, name, iface, topic)))
    return result
