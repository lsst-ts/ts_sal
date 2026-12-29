"""``validate`` step: XML/avsc interface definitions -> Avro schemas + model.

Port of the validate branch of salgeneratorKafka together with
parseXMLKafka.tcl, parseAvro.tcl, processgenerics.tcl and the revision code
handling of activaterevcodesKafka.tcl.

The XML reader intentionally reproduces the line oriented TCL parser (tags
are found by splitting each line on ``<``/``>``), because several generated
artefacts depend on its exact behaviour (e.g. multi-line descriptions are
replaced by a ts-xml.lsst.io link, entity references are kept verbatim).
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

from .config import Config
from .log import SalGenError, stdlog, trace
from .model import PRIVATE_FIELDS, FieldMeta, Interface, TopicDef, TopicMeta, get_alias
from .sysdict import SystemDictionary, generate_generics

__all__ = ["validate", "XmlInterfaceParser", "AVRO_RESERVED"]

AVRO_RESERVED = set(
    (
        "abstract any attribute boolean case char component const consumes context custom dec default "
        "double emits enum eventtype exception exit factory false finder fixed float getraises home "
        "import in inout interface limit local long module multiple native object octet oneway out "
        "primarykey private provides public publishes raises readonly sequence setraises short string "
        "struct supports switch true truncatable typedef typeid typeprefix union unsigned uses valuebase "
        "valuetype void wchar wstring"
    ).split()
)

AVRO_TYPES = set("boolean byte short int long longlong float double string unsigned const".split())

# IDL_Type -> type used in the topic declarations
_TYPE_MAP = {
    "long long": "long",
    "unsigned long long": "long",
    "byte": "int",
    "short": "int",
    "unsigned short": "int",
    "unsigned long": "long",
    "unsigned int": "int",
}

_PRIVATE_META = {
    "private_revCode": ("unitless", "Revision hashcode"),
    "private_sndStamp": ("second", "Time of instance publication"),
    "private_rcvStamp": ("second", "UTC Time of instance reception"),
    "private_efdStamp": ("second", "TAI Time of instance publication"),
    "private_kafkaStamp": ("second", "Time of instance publication"),
    "private_seqNum": ("unitless", "Sequence number"),
    "private_identity": ("unitless", "Identity of publisher"),
    "private_origin": ("unitless", "PID of publisher"),
}

_ACKCMD_META = ("ack", "error", "result", "identity", "origin", "cmdtype", "timeout")


def _split_tag(line: str) -> list[str]:
    return re.split(r"[<>]", line)


def topic_url(subsys: str, topic: str) -> str:
    """getTopicURL: link used instead of multi-line descriptions."""
    anchor = topic.split("_")[-1].lower()
    return (
        f"<A HREF=https://ts-xml.lsst.io/python/lsst/ts/xml/data/sal_interfaces/{subsys}.html#{anchor}>"
        f"{topic}</A>"
    )


def _add_private_metadata(iface: Interface, topic: str) -> None:
    meta = iface.metadata.setdefault(topic, TopicMeta())
    for name in PRIVATE_FIELDS:
        units, desc = _PRIVATE_META[name]
        meta.fields[name] = FieldMeta(desc, units, '1"')


class XmlInterfaceParser:
    """Accumulates one subsystem's XML files into an :class:`Interface`.

    One instance is used for all files of a subsystem, mirroring the TCL
    globals that persisted between ``parseXMLtoJson`` calls.
    """

    def __init__(self, iface: Interface, sysdict: SystemDictionary) -> None:
        self.iface = iface
        self.sysdict = sysdict
        self.enums_done: set[str] = set()
        # Output lines of SAL_<subsys>_enums.h, in emission order.
        self.enum_lines: list[str] = []
        self.index_enum_done = False

    # ----------------------------------------------------------------- enums
    def _emit_enum(self, key: str, prefix: str) -> None:
        if key not in self.iface.enums or key in self.enums_done:
            return
        for entry in self.iface.enums[key]:
            cnst = entry.strip("{}").split(":")[1] if ":" in entry else ""
            i: str | int = 1
            for ident in cnst.split(","):
                if "=" in ident:
                    name, value = ident.split("=", 1)
                    i = value.strip()
                    ident = name.strip()
                self.enum_lines.append(f" const long long {prefix}_{ident.strip(' ')}={i};")
                i = _tcl_incr(i)
        self.enums_done.add(key)

    def enums_to_cpp(self, alias: str) -> None:
        subsys = self.iface.subsys
        self._emit_enum(alias, alias)
        self._emit_enum(f"{subsys}_shared", f"{subsys}_shared")

    def indexed_enums_to_cpp(self) -> None:
        sub = self.sysdict[self.iface.subsys]
        if sub.keyed and sub.index_enumeration and not self.index_enum_done:
            for idx, name in sub.index_enumeration:
                self.enum_lines.append(f" const long long indexEnumeration_{name}={idx};")
            self.index_enum_done = True

    # ----------------------------------------------------------------- parse
    def parse(self, fname: Path) -> None:
        iface = self.iface
        subsys = fname.name.split("_")[0]
        check_generics = fname.name.endswith("_Generics.xml")
        generics_used: set[str] = set()
        if check_generics and subsys in self.sysdict:
            generics_used = {f"{subsys}_{g.strip()}" for g in self.sysdict[subsys].generics_used}

        lines = fname.read_text().splitlines()
        n = len(lines)
        pos = 0

        def getline() -> str | None:
            nonlocal pos
            if pos >= n:
                return None
            pos += 1
            return lines[pos - 1]

        ctype = ""
        alias = "shared"
        explanation = ""
        tname = "none"
        tdesc = False
        intopic = False
        topics_seen: set[str] = set()
        item = ""
        unit = ""
        typ = "unknown"
        isjarray = False
        desc = ""
        sdim = "1"
        idim: str | None = None
        fout = False

        while True:
            rec = getline()
            if rec is None:
                break
            st = rec.strip()
            if st.startswith("<!--") and not st.endswith("-->"):
                skip = True
                while skip:
                    rec = getline()
                    if rec is None:
                        break
                    st = rec.strip()
                    if st.endswith("-->"):
                        skip = False
                        rec = getline()
                        if rec is None:
                            break
                        st = rec.strip()
                        if st.startswith("<!--"):
                            skip = True
                if rec is None:
                    break
            parts = _split_tag(rec)
            tag = parts[1] if len(parts) > 1 else ""
            value = parts[2] if len(parts) > 2 else ""
            if tag == "Enumeration":
                if (parts[3] if len(parts) > 3 else "") != "/Enumeration":
                    rec = getline()
                    while rec is not None and (_split_tag(rec) + [""])[1] != "/Enumeration":
                        value = f"{value} {rec}"
                        rec = getline()

            if tag == "SALTelemetry":
                ctype, intopic, explanation = "telemetry", True, ""
            elif tag == "SALCommand":
                ctype, intopic, alias, explanation = "command", True, "", ""
            elif tag == "SALEvent":
                ctype, intopic, alias, explanation = "event", True, "", ""
            elif tag == "SALTelemetrySet":
                ctype = "telemetry"
            elif tag == "SALCommandSet":
                ctype = "command"
            elif tag == "SALEventSet":
                ctype = "event"
            if tag == "Alias" and alias != value:
                raise SalGenError(f"Alias does not match EFDB_Topic declaration for {value}")
            if tag == "Subsystem":
                subsys = value
            if tag == "Explanation":
                explanation = value
            if tag == "Enumeration":
                validate_enumeration(value)
                if intopic:
                    iface.enums.setdefault(alias, []).append(f"{item}:{value}")
                else:
                    iface.enums.setdefault(f"{subsys}_shared", []).append(f"generic_shared:{value}")
            if tag == "/SALEvent":
                intopic = False
                iface.evt_aliases.append(alias)
                if explanation != "":
                    iface.events.setdefault(alias, TopicDef(alias)).help = explanation
            if tag == "/SALCommand":
                intopic = False
                iface.cmd_aliases.append(alias)
                if explanation != "":
                    iface.commands.setdefault(alias, TopicDef(alias)).help = explanation
                ack = iface.metadata.setdefault(f"{subsys}_ackcmd", TopicMeta())
                ack.description = "Command ack replies"
                _add_private_metadata(iface, f"{subsys}_ackcmd")
                for f in _ACKCMD_META:
                    # (sic) the TCL code used these values for units and description
                    value = "second" if f in ("error", "result") else "unitless"
                    ack.field(f).units = value
                    ack.field(f).description = value
            if tag == "/SALTelemetry":
                iface.tlm_aliases.append(alias)
                intopic = False
                if explanation != "":
                    iface.telemetry.setdefault(alias, TopicDef(alias)).help = explanation
            if tag == "EFDB_Topic" and check_generics and value not in generics_used:
                trace(f"Skipping generic {value}")
                while True:
                    rec = getline()
                    if rec is None or rec.strip(" ")[:5] == "</SAL":
                        break
                tag = "ignore"
            if tag == "EFDB_Topic":
                if value.lower() in topics_seen:
                    raise SalGenError(f"duplicate EFDB_Topic = {value}")
                topics_seen.add(value.lower())
                tname = value
                stdlog(f"Translating {tname}")
                fout = True
                _add_private_metadata(iface, tname)
                tdesc = True
                iface.metadata[tname].description = "No description provided"
                alias = get_alias(tname)
                if ctype in ("command", "event"):
                    iface.topics(ctype)[alias] = TopicDef(alias)
                iface.desc.setdefault(alias, {})["help"] = ""
            if tag == "EFDB_Name":
                item, unit, typ, isjarray = value, "", "unknown", False
                desc, sdim = "", "1"
                if item.lower() in AVRO_RESERVED:
                    raise SalGenError(f"Invalid use of AVRO reserved token {item}")
            if tag in ("/SALEvent", "/SALCommand", "/SALTelemetry"):
                self.enums_to_cpp(alias)
            if tag == "IsJavaArray":
                isjarray = True
            if tag == "IDL_Type":
                typ = _TYPE_MAP.get(value, value)
            if tag == "IDL_Size":
                sdim = value
                iface.metadata[tname].field(item).size = value
            if tag == "Description":
                if rec.split("/")[-1] != "Description>":
                    desc = topic_url(subsys, tname)
                else:
                    desc = value
                if tdesc:
                    iface.desc.setdefault(alias, {})["help"] = desc
                    iface.metadata[tname].description = desc
                    tdesc = False
            if tag == "Count":
                idim = value
                fm = iface.metadata[tname].field(item)
                if fm.size is None:
                    fm.size = value
            if tag == "Units":
                unit = value.strip()
            if tag == "/item":
                chktype = typ.split()[1] if typ.split()[:1] == ["unsigned"] and len(typ.split()) > 1 else typ
                if chktype not in AVRO_TYPES:
                    raise SalGenError(f"Missing or invalid IDL_Type in {tname}: {item}")
                if typ in ("string", "char"):
                    declare = f"string<{sdim}> {item}" if _int(sdim) > 1 else f"string {item}"
                else:
                    if idim is None:
                        raise SalGenError(f"{tname}: item {item} has no Count")
                    declare = f"{typ} {item}({idim})" if _int(idim) > 1 or isjarray else f"{typ} {item}"
                if ctype in ("command", "event", "telemetry"):
                    topic = iface.topics(ctype).setdefault(alias, TopicDef(alias))
                    topic.params.append(declare)
                    topic.plist.append(item)
                iface.desc.setdefault(alias, {})[item] = desc
                if unit != "":
                    iface.units.setdefault(alias, {})[item] = unit
                fm = iface.metadata[tname].field(item)
                fm.description = desc
                fm.units = unit

        if fout:
            self.enums_to_cpp(alias)
            self.indexed_enums_to_cpp()

    # -------------------------------------------------------------- avsc
    def parse_avro(self, avsc: Path, avro_dir: Path) -> None:
        """parseAvro: add an Avro-defined telemetry topic (overrides XML)."""
        iface = self.iface
        subsys = iface.subsys
        avsc_data = json.loads(avsc.read_text())
        topic = avsc_data["name"]
        fqdn = f"{subsys}_{topic}"
        json_file = avro_dir / f"{fqdn}.json"
        if not json_file.exists():
            json_file = avro_dir / f"{subsys}_{avsc.stem}.json"
        avro_data = json.loads(json_file.read_text())
        stdlog(f"Translating {fqdn}")
        if topic in iface.tlm_aliases:
            stdlog(f"parseAvro: Avro topic {fqdn} overrides its XML definition")
        else:
            iface.tlm_aliases.append(topic)
        tdef = iface.telemetry.setdefault(topic, TopicDef(topic))
        tdef.params, tdef.plist = [], []
        meta = iface.metadata.setdefault(fqdn, TopicMeta())
        meta.description = avsc_data.get("description", "No description given")
        for field in avsc_data["fields"]:
            ftype = field["type"]
            if isinstance(ftype, list):
                non_null = [t for t in ftype if t != "null"]
                attr_type = non_null[0] if non_null else "null"
            elif isinstance(ftype, dict):
                attr_type = "type"  # TCL lsearch on a dict returns its first key
            else:
                attr_type = ftype
            tdef.params.append(f"{attr_type} {field['name']}")
            tdef.plist.append(field["name"])
        for field in avro_data["fields"]:
            meta.fields[field["name"]] = FieldMeta(
                field.get("description", "No description given"), field.get("units", "unitless"), "1"
            )


def _int(value: str) -> int:
    try:
        return int(value)
    except ValueError:
        return 0


def _tcl_incr(value: str | int) -> int:
    """``incr i 1`` on a value that may be written in hex/octal in the XML."""
    if isinstance(value, int):
        return value + 1
    v = value.strip()
    try:
        if v.lower().startswith(("0x", "-0x")):
            return int(v, 16) + 1
        if len(v) > 1 and v.startswith("0") and v.isdigit():
            return int(v, 8) + 1
        return int(v) + 1
    except ValueError as err:
        raise SalGenError(f"invalid enumeration value {value!r}") from err


def validate_enumeration(elist: str) -> None:
    if "=" in elist:
        for item in elist.split(","):
            if "=" not in item:
                raise SalGenError("illegal Enumeration , mixed use cases")


# ------------------------------------------------------------------- html
def _html_escape_desc(text: str) -> str:
    """The TCL code stored descriptions with ``"[]`` backslash escaped."""
    return text.replace('"', '\\"').replace("[", "\\[").replace("]", "\\]")


def _html_params(iface: Interface, alias: str, params: list[str], sep: str) -> list[str]:
    out = []
    for p in params:
        ident = re.split(r"[()]", p.split()[1])[0]
        d = iface.desc.get(alias, {}).get(ident, "unknown")
        d = _html_escape_desc(d)
        u = iface.units.get(alias, {}).get(ident)
        if u is not None:
            out.append(f"{p}{sep}({u}) - {d}<BR>")
        else:
            out.append(f"{p} - {d}<BR>")
    return out


def write_html_tables(config: Config, iface: Interface) -> None:
    subsys = iface.subsys
    html_dir = config.work_dir / "html" / subsys
    html_dir.mkdir(parents=True, exist_ok=True)
    head = "<TABLE BORDER=3 CELLPADDING=5 BGCOLOR=LightBlue  WIDTH=900>\n"

    if iface.cmd_aliases:
        stdlog(f"Generating html command table {subsys}")
        lines = [f"<H3>{subsys} Commands</H3><P><UL>", head + "<TR BGCOLOR=Yellow><B><TD>Command Alias</TD><TD>Parameter</TD></B></TR>"]
        for a in sorted(iface.cmd_aliases):
            lines.append(f"<TR><TD>{subsys}<BR>{a}</TD><TD> ")
            lines += _html_params(iface, a, iface.commands[a].params, "  ")
            lines.append("</TD></TR>")
        lines.append("</TABLE></UL><P>")
        (html_dir / f"{subsys}_Commands.html").write_text("\n".join(lines) + "\n")

    if iface.evt_aliases:
        stdlog(f"Generating html logevent table {subsys}")
        lines = [
            f"<H3>{subsys} Logevents</H3><P><UL>",
            head + "<TR BGCOLOR=Yellow><B><TD>Log Event Alias</TD><TD>Activity</TD><TD>Event\n"
            "</TD><TD>Parameter(s)</TD></B></TR>",
        ]
        for a in sorted(iface.evt_aliases):
            # TCL: set evt "$EVTS($subsys,$i) - - -" ; lindex 0 / 1
            lines.append(f"<TR><TD>{subsys}<BR>{a}</TD><TD>{a} </TD><TD>- </TD><TD> ")
            lines += _html_params(iface, a, iface.events[a].params, " ")
            lines.append("</TD></TR>")
        lines.append("</TABLE></UL><P>")
        (html_dir / f"{subsys}_Events.html").write_text("\n".join(lines) + "\n")

    if iface.tlm_aliases:
        stdlog(f"Generating html telemetry table {subsys}")
        lines = [
            f"<H3>{subsys} Telemetry</H3><P><UL>",
            head + "<TR BGCOLOR=Yellow><B><TD>Telemetry Stream</TD><TD>Parameter(s)</TD></B></TR>",
        ]
        for a in sorted(iface.tlm_aliases):
            lines.append(f"<TR><TD>{subsys}_{a}</TD><TD> ")
            tdef = iface.telemetry.get(a)
            if tdef is None or not tdef.plist:
                lines.append("n/a")
                continue
            lines += _html_params(iface, a, tdef.params, " ")
            lines.append("</TD></TR>")
        lines.append("</TABLE><EFDB_Topic/UL><P>")
        (html_dir / f"{subsys}_Telemetry.html").write_text("\n".join(lines) + "\n")


# ------------------------------------------------------------------ driver
def run_get_component_info(config: Config, subsys: str) -> None:
    """Generate the Avro JSON schemas with ts_xml's get_component_info."""
    exe = shutil.which("get_component_info")
    if exe is None:
        raise SalGenError("get_component_info (from ts_xml) not found on PATH")
    stdlog(f"Validating {subsys} interface Json format definitions")
    res = subprocess.run(
        [exe, "-o", str(config.avro_templates), subsys], capture_output=True, text=True
    )
    if res.returncode != 0:
        stdlog(res.stdout + res.stderr)
    elif config.verbose:
        stdlog(res.stdout)


def validate(config: Config, sysdict: SystemDictionary, subsys: str) -> Interface:
    """Run the validate step for one subsystem and persist the model."""
    avro_dir = config.avro_templates / subsys
    avro_dir.mkdir(parents=True, exist_ok=True)
    if (config.sal_interfaces_dir / subsys).exists():
        run_get_component_info(config, subsys)

    iface = Interface(subsys=subsys, keyed=sysdict[subsys].keyed)
    parser = XmlInterfaceParser(iface, sysdict)

    if (config.sal_interfaces_dir / "SALGenerics.xml").exists():
        stdlog("Add Generic Commands and Events")
        generate_generics(sysdict, subsys, config.work_dir, config.sal_version)

    for kind in ("Telemetry", "Commands", "Events"):
        xml = config.sal_interfaces_dir / subsys / f"{subsys}_{kind}.xml"
        if xml.exists() and xml.stat().st_size > 0:
            parser.parse(xml)
            stdlog(f"Imported {subsys} {kind} interface definitions")
    for avsc in sorted((config.avsc_interfaces_dir / subsys).glob("*.avsc")):
        parser.parse_avro(avsc, avro_dir)
    parser.parse(config.work_dir / f"{subsys}_Generics.xml")
    stdlog(f"Imported {subsys} Generic interface definitions")

    enums_h = config.work_dir / f"SAL_{subsys}_enums.h"
    enums_h.write_text("".join(line + "\n" for line in parser.enum_lines))
    write_html_tables(config, iface)

    iface.update_revcodes(config)
    iface.save(config)
    stdlog(f"Completed {subsys} validation\n\n")
    return iface
