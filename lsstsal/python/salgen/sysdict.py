"""SALSubsystems.xml / SALGenerics.xml handling.

Port of update_ts_xml_dictionary.tcl, add_system_dictionary.tcl and
processgenerics.tcl. The TCL ``SYSDIC`` array becomes :class:`SystemDictionary`
holding one :class:`Subsystem` per entry.
"""

from __future__ import annotations

import dataclasses
import re
from pathlib import Path

from .log import SalGenError, stdlog

__all__ = ["Subsystem", "SystemDictionary", "generate_generics"]


def _tag_value(line: str) -> tuple[str, str]:
    """Return (tag, value) the way TCL's ``split $rec "<>"`` did."""
    parts = re.split(r"[<>]", line)
    tag = parts[1] if len(parts) > 1 else ""
    value = parts[2] if len(parts) > 2 else ""
    return tag, value


@dataclasses.dataclass
class Subsystem:
    name: str
    description: str = ""
    generics_used: list[str] = dataclasses.field(default_factory=list)
    keyed: bool = False
    # (index, name) pairs, e.g. [("1", "CameraHexapod"), ("2", "M2Hexapod")]
    index_enumeration: list[tuple[str, str]] = dataclasses.field(default_factory=list)
    runtime_languages: set[str] = dataclasses.field(default_factory=set)

    @property
    def generics_used_str(self) -> str:
        """Comma separated list, as stored in ``SYSDIC(name,genericsUsed)``."""
        return ",".join(self.generics_used)

    def index_name(self, idx: str) -> str | None:
        for i, name in self.index_enumeration:
            if i == idx:
                return name
        return None


class SystemDictionary:
    """Parsed SALSubsystems.xml plus the generic topic categories."""

    def __init__(self, sal_interfaces_dir: Path) -> None:
        self.sal_interfaces_dir = sal_interfaces_dir
        self.subsystems: dict[str, Subsystem] = {}
        # category -> list of generic names (without the SALGeneric_ prefix)
        self.categories: dict[str, list[str]] = {}
        self.valid_generics: set[str] = set()

        subsystems_xml = sal_interfaces_dir / "SALSubsystems.xml"
        if not subsystems_xml.exists():
            raise SalGenError(f"{subsystems_xml} not found", 7)
        self._parse_generics(sal_interfaces_dir / "SALGenerics.xml")
        self._parse_subsystems(subsystems_xml)

    # ---------------------------------------------------------------- access
    @property
    def systems(self) -> list[str]:
        return sorted(self.subsystems)

    def __contains__(self, name: str) -> bool:
        return name in self.subsystems

    def __getitem__(self, name: str) -> Subsystem:
        return self.subsystems[name]

    def category(self, name: str) -> list[str]:
        return self.categories.get(name, [])

    # --------------------------------------------------------------- parsing
    def _parse_generics(self, path: Path) -> None:
        gname = ""
        for line in path.read_text().splitlines():
            tag, value = _tag_value(line)
            if tag == "EFDB_Topic":
                self.valid_generics.add(value[11:])
                gname = "_".join(value.split("_")[1:])
            elif tag == "Category":
                self.categories.setdefault(value, []).append(gname)

    def _parse_subsystems(self, path: Path) -> None:
        current: Subsystem | None = None
        for line in path.read_text().splitlines():
            tag, value = _tag_value(line)
            if tag == "Name":
                current = Subsystem(value)
                self.subsystems[value] = current
            if current is None:
                continue
            if tag == "Description":
                current.description = value
                current.generics_used = list(self.category("mandatory"))
            elif tag == "AddedGenerics":
                self._add_generics(current, value)
            elif tag == "Generics":
                stdlog("WARNING : Deprecated <Generics> tag found, ignoring")
            elif tag in ("Enumeration", "IndexEnumeration"):
                if value not in ("", "no"):
                    current.keyed = True
                    current.index_enumeration = []
                    idx = 1
                    for item in value.split(","):
                        if "=" in item:
                            name, sidx = item.split("=", 1)
                            current.index_enumeration.append((sidx.strip(), name.strip()))
                        else:
                            current.index_enumeration.append((str(idx), item))
                            idx += 1
            elif tag == "RuntimeLanguages":
                for lang in value.split(","):
                    current.runtime_languages.add(lang.strip().lower())
                if "labview" in current.runtime_languages:
                    current.runtime_languages.add("cpp")

    def _add_generics(self, subsys: Subsystem, glist: str) -> None:
        used = list(self.category("mandatory"))
        if glist != "":
            for item in glist.split(","):
                item = item.strip(" ")
                if item in self.categories:
                    used.extend(self.categories[item])
                else:
                    used.append(item)
        subsys.generics_used = used


def generate_generics(sysdict: SystemDictionary, subsys: str, work_dir: Path, sal_version: str) -> Path:
    """Write ``<work>/<subsys>_Generics.xml`` with the generics the CSC uses.

    Port of ``generategenerics``/``filtergenerics``: copies SALGenerics.xml,
    dropping every SALCommand/SALEvent not listed in the subsystem's
    generics, then substitutes ``SALGeneric`` and ``SALVersion``.
    """
    used = set(sysdict[subsys].generics_used)
    src = (sysdict.sal_interfaces_dir / "SALGenerics.xml").read_text().splitlines()
    out: list[str] = src[:2]
    i = 2
    while i < len(src):
        rec = src[i]
        i += 1
        tag, _ = _tag_value(rec)
        if tag not in ("SALCommand", "SALEvent"):
            out.append(rec)
            continue
        closing = "/" + tag
        block: list[str] = []
        copy = False
        while tag != closing and i < len(src):
            rec = src[i]
            i += 1
            tag, value = _tag_value(rec)
            block.append(rec)
            if tag == "EFDB_Topic":
                generic = "_".join(value.split("_")[1:])
                copy = generic in used
        if copy:
            stdlog(f"Enabling {generic}")
            out.append(f"    <{closing[1:]}>")
            out.extend(block)
    text = "\n".join(out) + "\n"
    text = text.replace("SALGeneric", subsys).replace("SALVersion", sal_version)
    dest = work_dir / f"{subsys}_Generics.xml"
    dest.write_text(text)
    return dest
