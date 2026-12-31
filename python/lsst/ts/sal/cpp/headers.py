"""SAL_<subsys>C.h and SAL_<subsys>LV.h (port of ``makesalincl``/``genackcmdincl``)."""

from __future__ import annotations

from pathlib import Path

from ..jinja_render import JinjaRender
from .structs import TopicStruct

__all__ = ["c_header", "lv_header", "write_struct_headers"]


def c_header(subsys: str, structs: list[TopicStruct]) -> str:
    lines = [
        f"#ifndef _SAL_{subsys}C_",
        f"#define _SAL_{subsys}C_",
        "#include <string>",
        "#include <vector>",
        "using namespace std;",
    ]
    for s in structs:
        cname = f"{subsys}_{s.name}C"
        lines += [
            f"struct {cname} {{",
            "  double  private_rcvStamp;",
            "#ifdef SAL_DEBUG_CSTRUCTS",
            f'  {cname}()  {{ std::cout << "{cname}()"  << std::endl; }}',
            f'  ~{cname}() {{ std::cout << "~{cname}()"  << std::endl; }}',
            "#endif",
        ]
        lines += [f.declaration for f in s.fields]
        lines.append("};")
    text = "\n".join(lines) + "\n"
    # TCL: genackcmdincl ran whenever CMD_ALIASES(subsys) existed, which
    # checkTopicTypes always guaranteed (possibly as an empty list).
    text += JinjaRender().render("ackcmd_c.h.j2", subsys=subsys)
    return text + "#endif\n"


def lv_header(subsys: str, structs: list[TopicStruct]) -> str:
    text = JinjaRender().render("lvtypes.h.j2")
    lines = []
    for s in structs:
        lines.append(f"typedef struct {subsys}_{s.name}LV {{")
        lines += [f.declaration for f in s.fields]
        lines.append(f"}} {subsys}_{s.name}_Ctl;")
    if lines:
        text += "\n".join(lines) + "\n"
    return text + JinjaRender().render("ackcmd_lv.h.j2", subsys=subsys)


def write_struct_headers(src_dir: Path, subsys: str, structs: list[TopicStruct]) -> None:
    (src_dir / f"SAL_{subsys}C.h").write_text(c_header(subsys, structs))
    (src_dir / f"SAL_{subsys}LV.h").write_text(lv_header(subsys, structs))
