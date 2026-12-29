"""In-memory model of one SAL interface (subsystem/CSC).

Replaces the TCL global arrays ``CMDS``/``EVTS``/``TLMS``, ``CMD_ALIASES``/
``EVENT_ALIASES``/``TLM_ALIASES``, ``EVENT_ENUM``/``EVENT_ENUMS``, ``DESC``,
``UNITS``, ``METADATA`` and ``REVCODE``. ``validate`` builds the model and
stores it as ``avro-templates/<subsys>_model.json``; every later step loads it
from there (the TCL scripts used ``<subsys>_cmddef.tcl`` & co. for the same
purpose).

Alias semantics follow the TCL implementation exactly, since the generated
code depends on them: an alias is the topic name without the subsystem and
``command_``/``logevent_`` prefix, and enumerations/descriptions are keyed by
alias only (so a telemetry and an event topic sharing an alias share them).
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
from pathlib import Path
from typing import Any

from .config import Config
from .log import SalGenError

__all__ = [
    "TopicDef",
    "Interface",
    "get_alias",
    "avro_method",
    "avro_namespace",
    "compute_revcodes",
    "PRIVATE_FIELDS",
]

KINDS = ("command", "event", "telemetry")

# private_ fields every topic carries (add_private_json.tcl), in schema order.
PRIVATE_FIELDS = (
    "private_revCode",
    "private_sndStamp",
    "private_rcvStamp",
    "private_efdStamp",
    "private_kafkaStamp",
    "private_seqNum",
    "private_identity",
    "private_origin",
)


def get_alias(topic: str) -> str:
    """``<subsys>_[command_|logevent_]<name>`` -> ``<name>`` (TCL getAlias)."""
    parts = topic.split("_")
    if len(parts) > 1 and parts[1] in ("command", "logevent"):
        return "_".join(parts[2:])
    return "_".join(parts[1:])


def avro_method(item: str) -> str:
    """Avro accessor suffix: drop ``_`` and UpperCamelCase (getAvroMethod)."""
    return "".join(p[:1].upper() + p[1:] for p in item.split("_"))


def avro_namespace(config: Config) -> str:
    """Avro namespace prefix shared with ts_salobj (getAvroNamespace)."""
    return f"lsst.{config.topic_subname}."


def compute_revcodes(avro_dir: Path, subsys: str) -> dict[str, str]:
    """md5 of every ``<subsys>_*.json`` schema, truncated to 8 hex digits."""
    files = sorted(avro_dir.glob(f"{subsys}_*.json"))
    if not files:
        raise SalGenError(
            f"No JSON files found in avro-templates/{subsys}/ - cannot generate revcodes "
            "(ensure ts_xml is installed and get_component_info ran successfully)"
        )
    return {f.stem: hashlib.md5(f.read_bytes()).hexdigest()[:8] for f in files}


@dataclasses.dataclass
class TopicDef:
    """One topic as described by the XML (``CMDS``/``EVTS``/``TLMS`` entry).

    ``params`` holds the IDL-like declarations used by the generators, e.g.
    ``"double position(6)"`` or ``"string<8> name"``; ``plist`` holds the bare
    field names in the same order.
    """

    alias: str
    params: list[str] = dataclasses.field(default_factory=list)
    plist: list[str] = dataclasses.field(default_factory=list)
    help: str | None = None


@dataclasses.dataclass
class FieldMeta:
    description: str = ""
    units: str = ""
    # None: never set (TCL "info exists" false)
    size: str | None = None


@dataclasses.dataclass
class TopicMeta:
    description: str = "No description provided"
    fields: dict[str, FieldMeta] = dataclasses.field(default_factory=dict)

    def field(self, name: str) -> FieldMeta:
        return self.fields.setdefault(name, FieldMeta())


@dataclasses.dataclass
class Interface:
    """Everything known about one subsystem after ``validate``."""

    subsys: str
    keyed: bool = False
    # Ordered alias lists, in the order the TCL accumulated them.
    cmd_aliases: list[str] = dataclasses.field(default_factory=list)
    evt_aliases: list[str] = dataclasses.field(default_factory=list)
    tlm_aliases: list[str] = dataclasses.field(default_factory=list)
    commands: dict[str, TopicDef] = dataclasses.field(default_factory=dict)
    events: dict[str, TopicDef] = dataclasses.field(default_factory=dict)
    telemetry: dict[str, TopicDef] = dataclasses.field(default_factory=dict)
    # EVENT_ENUM(alias) -> ["item:value", ...]; shared enums use key
    # "<subsys>_shared" and item "generic_shared".
    enums: dict[str, list[str]] = dataclasses.field(default_factory=dict)
    # DESC(subsys,alias,item) / UNITS(subsys,alias,item); item "help" is the
    # topic description. Values are raw (unescaped) text.
    desc: dict[str, dict[str, str]] = dataclasses.field(default_factory=dict)
    units: dict[str, dict[str, str]] = dataclasses.field(default_factory=dict)
    # METADATA, keyed by full topic name (e.g. "Test_command_setScalars").
    metadata: dict[str, TopicMeta] = dataclasses.field(default_factory=dict)
    # REVCODE, keyed by full topic name -> 8 hex digits.
    revcodes: dict[str, str] = dataclasses.field(default_factory=dict)

    # ------------------------------------------------------------- helpers
    def topics(self, kind: str) -> dict[str, TopicDef]:
        return {"command": self.commands, "event": self.events, "telemetry": self.telemetry}[kind]

    def aliases(self, kind: str) -> list[str]:
        return {"command": self.cmd_aliases, "event": self.evt_aliases, "telemetry": self.tlm_aliases}[kind]

    @property
    def has_commands(self) -> bool:
        return bool(self.cmd_aliases)

    @property
    def has_events(self) -> bool:
        return bool(self.evt_aliases)

    @property
    def has_telemetry(self) -> bool:
        return bool(self.tlm_aliases)

    def active_topics(self) -> list[str]:
        """``ACTIVETOPICS`` as computed by checkTopicTypes."""
        active = ["ackcmd"] if self.has_commands else []
        active += [f"command_{a}" for a in sorted(self.cmd_aliases)]
        active += [f"logevent_{a}" for a in sorted(self.evt_aliases)]
        active += sorted(self.tlm_aliases)
        return active

    def revcode(self, topic: str, short: bool = False) -> str:
        """Port of getRevCode: ``"_xxxxxxxx"`` when *short*, else the code."""
        parts = topic.split("_")
        if len(parts) == 2 and parts[-1] in ("command", "logevent"):
            return ""
        code = self.revcodes[topic]
        return f"_{code[:8]}" if short else code

    def field_size(self, topic: str, item: str) -> int:
        size = self.metadata[topic].fields[item].size
        return int(size.rstrip('"')) if size else 1

    # ---------------------------------------------------------- persistence
    @staticmethod
    def model_path(config: Config, subsys: str) -> Path:
        return config.avro_templates / f"{subsys}_model.json"

    def to_json(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> "Interface":
        iface = cls(subsys=data["subsys"], keyed=data["keyed"])
        iface.cmd_aliases = data["cmd_aliases"]
        iface.evt_aliases = data["evt_aliases"]
        iface.tlm_aliases = data["tlm_aliases"]
        for kind, attr in (("command", "commands"), ("event", "events"), ("telemetry", "telemetry")):
            setattr(iface, attr, {k: TopicDef(**v) for k, v in data[attr].items()})
        iface.enums = data["enums"]
        iface.desc = data["desc"]
        iface.units = data["units"]
        iface.metadata = {
            t: TopicMeta(m["description"], {f: FieldMeta(**fm) for f, fm in m["fields"].items()})
            for t, m in data["metadata"].items()
        }
        iface.revcodes = data["revcodes"]
        return iface

    def save(self, config: Config) -> Path:
        path = self.model_path(config, self.subsys)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_json(), indent=1) + "\n")
        return path

    @classmethod
    def load(cls, config: Config, subsys: str) -> "Interface":
        path = cls.model_path(config, subsys)
        if not path.exists():
            raise SalGenError(f"{path} not found - run 'salgeneratorKafka {subsys} validate' first")
        return cls.from_json(json.loads(path.read_text()))

    def update_revcodes(self, config: Config) -> None:
        self.revcodes = compute_revcodes(config.avro_templates / self.subsys, self.subsys)
