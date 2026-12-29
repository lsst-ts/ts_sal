"""Per topic C++ code fragments (port of ``updatecfragments``).

The TCL generator wrote these to ``include/SAL_<subsys>_<topic><kind>.tmp``
and pasted them into SAL_<subsys>.cpp and the test programs. Here they are
kept in memory (:data:`lsst.ts.sal.salgen.cpptypes.Fragments`); set the environment
variable ``SALGEN_WRITE_FRAGMENTS=1`` to also write the historic files.
"""

from __future__ import annotations

import os
from pathlib import Path

from ..config import Config
from ..cpptypes import FRAGMENT_KINDS, Fragments
from ..log import stdlog
from ..model import Interface
from .structs import FieldInfo, TopicStruct, parse_topic_structs

__all__ = ["build_fragments", "fragments_for_structs", "write_fragment_files"]


class _Collector:
    """Accumulates ``puts``-style lines for every fragment kind."""

    def __init__(self) -> None:
        self.parts: dict[str, list[str]] = {kind: [] for kind in FRAGMENT_KINDS}

    def puts(self, kind: str, text: str) -> None:
        self.parts[kind].append(text + "\n")

    def result(self) -> dict[str, str]:
        return {kind: "".join(lines) for kind, lines in self.parts.items()}


def _scan_format(f: FieldInfo) -> str:
    if f.int:
        if f.long or f.longlong:
            return "%ld" if f.longlong else "%d"
        if f.short:
            return "%hd"
        if f.byte:
            return "%hhu"
        return "%d"
    return "%lf" if f.double else "%f"


def _array_fragments(out: _Collector, f: FieldInfo, base: str, topic: str) -> None:
    n, dim, idx = f.name, f.dim, f.idx
    mem = f"{base}_memIO->client[LVClient]"
    out.puts("Cput", f"    Instance.{n}.insert(Instance.{n}.end() ,data->{n}.begin(), data->{n}.end());")
    out.puts("Cget", f"    for (int iseq=0;iseq<{dim};iseq++) {{data->{n}[iseq] = Instance.{n}[iseq];}}")
    out.puts(
        "Cget",
        f"    for (int iseq=0;iseq<{dim};iseq++) {{lastSample_{topic}.{n}[iseq] = Instance.{n}[iseq];}}",
    )
    out.puts(
        "LCget",
        f"    for (int iseq=0;iseq<{dim};iseq++) {{data->{n}[iseq] = lastSample_{topic}.{n}[iseq];}}",
    )
    out.puts("Csub", f'       cout << "    {n} : " << SALInstance.{n}[0] << endl;')
    out.puts("Cpub", f"    for (int i=0;i<{dim};i++){{myData.{n}[i] = i+iseq;}}")
    out.puts("Cout", f'       cout << "    {n} : " << data->{n}[0] << endl;')
    out.puts(
        "shmout",
        f"""
           int {n}Size = (*(data->{n}))->size ;
           for (int i=0;i<{dim} && i<{n}Size;i++){{{mem}.shmemOutgoing_{topic}.{n}[i] = (*(data->{n}))->data[i];}}
           if (iverbose > 1) {{
             cout << "Client " << LVClient << " Outgoing array {n}, size = " << {n}Size << endl;
           }}
""",
    )
    out.puts(
        "shmin",
        f"""
           int {n}Size = {dim};
           (*(data->{n}))->size = {n}Size;
           for (int i=0;i<{dim};i++){{(*(data->{n}))->data[i] = {mem}.shmemIncoming_{topic}.{n}[i];}}
           if (iverbose > 1) {{
             cout << "Client " << LVClient << " Incoming array {topic} {n}, size = " << {n}Size << endl;
           }}
""",
    )
    out.puts("Ppub", f"for i in range(0,{dim}):\n  myData.{n}[i]=i")
    out.puts(
        "monout",
        f"""    for (int i=0;i<{dim};i++) {{Outgoing_{topic}->{n}[i]={mem}.shmemOutgoing_{topic}.{n}[i];}}
           if (iverbose > 1) {{
             cout << "Outgoing array {topic} {n}, size = " << {dim} << endl;
           }}""",
    )
    out.puts(
        "monin",
        f"""              for (int i=0;i<{dim};i++) {{{mem}.shmemIncoming_{topic}.{n}[i]=Incoming_{topic}->{n}[i];}}
           if (iverbose > 1) {{
             cout << "Incoming array {topic} {n}, size = " << {dim} << endl;
           }}""",
    )
    if f.boolean:
        out.puts(
            "Cargs",
            f"""    for (int i = 0; i < {dim}; i++) {{
      int booleanValue = 0;
      sscanf(argv[{idx} + i], "%d", &booleanValue);
      myData.{n}[i] = (booleanValue != 0);
    }}""",
        )
        converter = "int"
    else:
        converter = "float"
        if f.int:
            converter = "long" if (f.long or f.longlong) else "int"
        out.puts(
            "Cargs",
            f"""    for (int i = 0; i < {dim}; i++) {{
      sscanf(argv[{idx} + i], "{_scan_format(f)}", &myData.{n}[i]);
    }}""",
        )
    out.puts("Pargs", f"for i in range(0,{dim}):\n  myData.{n}[i] = {converter}(sys.argv[{idx} + i])")


def _string_fragments(out: _Collector, f: FieldInfo, base: str, topic: str) -> None:
    n, dim, idx = f.name, f.dim, f.idx
    mem = f"{base}_memIO->client[LVClient]"
    out.puts("Cget", f"    data->{n}=Instance.{n};")
    out.puts("Cget", f"    lastSample_{topic}.{n}=Instance.{n};")
    out.puts("LCget", f"   data->{n} = lastSample_{topic}.{n};")
    if dim > 0:
        # never reached: typejsontoc sets dim to -1 for strings
        out.puts(
            "Cchk",
            f"""
    if ( data->{n}.length() > {dim} ) {{
         cout << "=== [ {topic} ] Item {n} exceeds AVRO string length" << endl;
         throw std::length_error("AVRO String too large");
    }}""",
        )
    out.puts("Cput", f"    Instance.{n} = data->{n}.c_str();")
    out.puts("Csub", f'    cout << "    {n} : " << SALInstance.{n} << endl;')
    out.puts("Cpub", f'    myData.{n}="RO";')
    out.puts("Cargs", f"    myData.{n}=argv[{idx}];")
    out.puts("Cout", f'    cout << "    {n} : " << data->{n} << endl;')
    if n not in ("device", "property", "action", "itemValue"):
        copydim = 999 if dim < 0 else dim
        buf_out = f"{mem}.{topic}LV_{n}_bufferOut"
        buf_in = f"{mem}.{topic}LV_{n}_bufferIn"
        out.puts(
            "shmout",
            f"""
           int {n}Size = (*(data->{n}))->size ;
           int i{n};
           for (i{n}=0;i{n}<{copydim} && i{n}<{n}Size;i{n}++){{{buf_out}[i{n}] = (*(data->{n}))->data[i{n}];}}
           {buf_out}[i{n}] = 0;
           if (iverbose > 1) {{
             cout << "Client " << LVClient << " Outgoing string {topic} {n}, " << {buf_out} << endl;
           }}
""",
        )
        out.puts(
            "shmin",
            f"""
           int {n}Size = strlen({buf_in});
           NumericArrayResize(5, 1, (UHandle*)(&(data->{n})), {n}Size);
           (*(data->{n}))->size = {n}Size;
           for (int i=0;i<{n}Size;i++){{(*(data->{n}))->data[i] = {buf_in}[i];}}
           if (iverbose > 1) {{
             cout << "Client " << LVClient << " Incoming string {topic} {n}, " << {buf_in} << endl;
           }}
""",
        )
    out.puts("Pargs", f"myData.{n}=sys.argv[{idx}]")
    out.puts("Ppub", f'myData.{n}="RO"')
    out.puts(
        "monout",
        f"""             Outgoing_{topic}->{n}={mem}.{topic}LV_{n}_bufferOut;
           if (iverbose > 1) {{
             cout << "Outgoing {topic} {n} =  " << Outgoing_{topic}->{n} << endl;
           }}""",
    )
    out.puts(
        "monin",
        f"""             strncpy({mem}.{topic}LV_{n}_bufferIn,Incoming_{topic}->{n}.c_str(),1000);
           if (iverbose > 1) {{
             cout << "Incoming {topic} {n} =  " << Incoming_{topic}->{n} << endl;
           }}""",
    )


def _scalar_fragments(out: _Collector, f: FieldInfo, base: str, topic: str) -> None:
    n, idx = f.name, f.idx
    mem = f"{base}_memIO->client[LVClient]"
    out.puts("Cget", f"    data->{n} = Instance.{n};")
    out.puts("Cget", f"    lastSample_{topic}.{n} = Instance.{n};")
    out.puts("LCget", f"   data->{n} = lastSample_{topic}.{n};")
    out.puts("Cput", f"    Instance.{n} = data->{n};")
    out.puts("Csub", f'    cout << "    {n} : " << SALInstance.{n} << endl;')
    out.puts("Cout", f'    cout << "    {n} : " << data->{n} << endl;')
    out.puts(
        "shmout",
        f"""           {mem}.shmemOutgoing_{topic}.{n} = data->{n};
           if (iverbose > 1) {{
             cout << "Client " << LVClient << " Outgoing {topic} {n} =  " << data->{n} << endl;
           }}""",
    )
    out.puts(
        "shmin",
        f"""           data->{n} = {mem}.shmemIncoming_{topic}.{n};
           if (iverbose > 1) {{
             cout << "Client " << LVClient << " Incoming {topic} {n} =  " << data->{n} << endl;
           }}""",
    )
    out.puts(
        "monout",
        f"""           Outgoing_{topic}->{n}={mem}.shmemOutgoing_{topic}.{n};
           if (iverbose > 1) {{
             cout << "Outgoing {topic} {n} =  " << Outgoing_{topic}->{n} << endl;
           }}""",
    )
    out.puts(
        "monin",
        f"""           {mem}.shmemIncoming_{topic}.{n}=Incoming_{topic}->{n};
           if (iverbose > 1) {{
             cout << "Incoming {topic} {n} =  " << Incoming_{topic}->{n} << endl;
           }}""",
    )
    if f.boolean:
        out.puts("Ppub", f"myData.{n} = 1")
        out.puts("Cpub", f"    myData.{n} = 1;")
        out.puts(
            "Cargs",
            f'    {{ int booleanValue = 0; sscanf(argv[{idx}], "%d", &booleanValue); myData.{n} = (booleanValue != 0); }}',
        )
        out.puts("Pargs", f"myData.{n}=int(sys.argv[{idx}])")
    elif f.int:
        out.puts("Ppub", f"myData.{n} = 1")
        out.puts("Cpub", f"    myData.{n} = 1;")
        if f.long or f.longlong:
            if f.long:
                out.puts("Cargs", f'    sscanf(argv[{idx}], "%d", &myData.{n});')
            if f.longlong:
                out.puts("Cargs", f'    sscanf(argv[{idx}], "%ld", &myData.{n});')
            out.puts("Pargs", f"myData.{n}=long(sys.argv[{idx}])")
        else:
            out.puts("Cargs", f'    sscanf(argv[{idx}], "{_scan_format(f)}", &myData.{n});')
            out.puts("Pargs", f"myData.{n}=int(sys.argv[{idx}])")
    else:
        out.puts("Ppub", f"myData.{n} = 1.0")
        out.puts("Pargs", f"myData.{n}=float(sys.argv[{idx}])")
        out.puts("Cpub", f"    myData.{n} = 1.0;")
        out.puts("Cargs", f'    sscanf(argv[{idx}], "{_scan_format(f)}", &myData.{n});')


def topic_fragments(base: str, struct: TopicStruct) -> dict[str, str]:
    """All fragment kinds of one topic."""
    topic = f"{base}_{struct.name}"
    mem = f"{base}_memIO->client[LVClient]"
    out = _Collector()
    out.puts("shmin", f"\n           data->private_rcvStamp = {mem}.shmemIncoming_{topic}.private_rcvStamp;")
    out.puts(
        "monin",
        f"\n             {mem}.shmemIncoming_{topic}.private_rcvStamp = Incoming_{topic}->private_rcvStamp;",
    )
    for f in struct.fields:
        if f.array:
            _array_fragments(out, f, base, topic)
        elif f.string:
            _string_fragments(out, f, base, topic)
        else:
            _scalar_fragments(out, f, base, topic)
    return out.result()


def fragments_for_structs(base: str, structs: list[TopicStruct]) -> Fragments:
    return {s.name: topic_fragments(base, s) for s in structs}


def build_fragments(config: Config, iface: Interface) -> Fragments:
    """Fragments of every topic, from the avrogencpp headers in <subsys>/cpp/src."""
    src_dir = config.work_dir / iface.subsys / "cpp" / "src"
    return fragments_for_structs(iface.subsys, parse_topic_structs(src_dir, iface))


def fragments_requested() -> bool:
    return os.environ.get("SALGEN_WRITE_FRAGMENTS", "") not in ("", "0")


def write_fragment_files(include_dir: Path, subsys: str, fragments: Fragments) -> None:
    """Write the historic ``SAL_<subsys>_<topic><kind>.tmp`` files."""
    include_dir.mkdir(parents=True, exist_ok=True)
    for name, kinds in fragments.items():
        for kind, text in kinds.items():
            (include_dir / f"SAL_{subsys}_{name}{kind}.tmp").write_text(text)
    stdlog(f"Wrote code fragments for {len(fragments)} topics to {include_dir}")
