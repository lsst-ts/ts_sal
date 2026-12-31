"""Unit tests of the salgen core. Run: pytest tests

Tests that need ts_xml run only when TS_XML_DIR points at a checkout.
"""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from lsst.ts.sal.cli import parse_args
from lsst.ts.sal.cpptypes import CppProgram
from lsst.ts.sal.build import _unique_targets
from lsst.ts.sal.config import Config
from lsst.ts.sal.log import SalGenError
from lsst.ts.sal.model import Interface, TopicDef, avro_method, get_alias
from lsst.ts.sal.rpm import RpmBuilder, short_version
from lsst.ts.sal.jinja_render import JinjaRender
from lsst.ts.sal.validate import _tcl_incr, topic_url, validate_enumeration


def test_get_alias() -> None:
    assert get_alias("Test_command_setScalars") == "setScalars"
    assert get_alias("Test_logevent_heartbeat") == "heartbeat"
    assert get_alias("Test_scalars") == "scalars"
    assert get_alias("MTM1M3_forceActuatorData") == "forceActuatorData"


def test_avro_method() -> None:
    assert avro_method("private_sndStamp") == "PrivateSndStamp"
    assert avro_method("int0") == "Int0"


def test_enum_increment_follows_tcl() -> None:
    assert _tcl_incr(1) == 2
    assert _tcl_incr("04") == 5  # octal, as TCL incr
    assert _tcl_incr("0x05") == 6
    assert _tcl_incr(" 7 ") == 8


def test_validate_enumeration() -> None:
    validate_enumeration("A, B, C")
    validate_enumeration("A=1, B=2")
    with pytest.raises(SalGenError):
        validate_enumeration("A=1, B")


def test_topic_url() -> None:
    assert topic_url("Test", "Test_logevent_heartbeat") == (
        "<A HREF=https://ts-xml.lsst.io/python/lsst/ts/xml/data/sal_interfaces/Test.html#heartbeat>"
        "Test_logevent_heartbeat</A>"
    )


def test_parse_args() -> None:
    opts, subs, rel = parse_args(["Test", "sal", "CPP", "Script", "version=3"])
    assert opts == {"sal", "cpp"}
    assert subs == ["Test", "Script"]
    assert rel == "3"


def test_model_roundtrip() -> None:
    iface = Interface("Test", keyed=True, cmd_aliases=["start"], tlm_aliases=["scalars"])
    iface.commands["start"] = TopicDef("start", ["string configurationOverride"], ["configurationOverride"])
    iface.revcodes = {"Test_ackcmd": "3a49d1f3", "Test_command_start": "0123abcd"}
    copy = Interface.from_json(iface.to_json())
    assert copy == iface
    assert copy.revcode("Test_command_start", short=True) == "_0123abcd"
    assert copy.active_topics() == ["ackcmd", "command_start", "scalars"]


def test_unique_cmake_targets() -> None:
    progs = [
        CppProgram("sacpp_Test_pub", ["Test_arrays/cpp/src/a.cpp"], "Test_arrays/cpp/standalone"),
        CppProgram("sacpp_Test_pub", ["Test_scalars/cpp/src/b.cpp"], "Test_scalars/cpp/standalone"),
        CppProgram("sacpp_Test_all_commander", ["Test/cpp/src/c.cpp"], "Test/cpp/src"),
    ]
    targets = [t["target"] for t in _unique_targets(progs)]
    assert len(set(targets)) == 3
    assert targets[2] == "sacpp_Test_all_commander"


@pytest.mark.skipif(not os.environ.get("TS_XML_DIR"), reason="TS_XML_DIR not set")
def test_system_dictionary() -> None:
    from lsst.ts.sal.sysdict import SystemDictionary

    base = Path(os.environ["TS_XML_DIR"]) / "python" / "lsst" / "ts" / "xml" / "data" / "sal_interfaces"
    sd = SystemDictionary(base)
    assert sd["Test"].keyed
    assert ("1", "any") in sd["Test"].index_enumeration
    assert not sd["ATDome"].keyed
    assert "command_start" in sd["Test"].generics_used


def test_ts_sal_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = Config(tmp_path, tmp_path, tmp_path, tmp_path, "11.0.1", "28.1.0", "1.12.0", "sal", "sal")
    monkeypatch.setenv("TS_SAL_DIR", str(tmp_path))
    monkeypatch.delenv("TS_SAL_DIR")
    # assert (config.scripts_dir / "leap-seconds.list").is_file()


def test_apidoc_rpm_templates() -> None:
    templates_dir = Path(__file__).parents[1] / "python" / "lsst" / "ts" / "sal" / "data" / "templates"
    JinjaRender().set_directory(templates_dir / "apidoc")
    page = JinjaRender().render("mainpage.dox.j2", name="SAL_Test", cpp=True, structs=["SAL_Test_startC"])
    assert "@mainpage SAL_Test" in page
    assert "- ::SAL_Test_startC\n" in page

    JinjaRender().set_directory(templates_dir / "rpm")
    spec = JinjaRender().render(
        "subsystem.spec.j2", subsys="Test", rpmversion="28.1.0", release="11.0.1", work_dir="/w", files=["/opt/a"]
    )
    assert "Name: Test\nVersion: 28.1.0\n" in spec
    assert "%files\n/opt/a\n" in spec


def test_short_version() -> None:
    assert short_version("28.1.0-11-g8e6d97ef") == "28.1.0"
    assert short_version("11.0.2.dev12+g80db74ee9") == "11.0.2"


def test_rpm_needs_libraries(tmp_path: Path) -> None:
    config = Config(tmp_path, tmp_path, tmp_path, tmp_path, "11.0.1", "28.1.0", "1.12.0", "sal", "sal")

    def builder(*languages: str) -> RpmBuilder:
        return RpmBuilder(config, {"Test": SimpleNamespace(runtime_languages=set(languages))}, "Test")

    builder("java").check_libraries()
    (tmp_path / "lib").mkdir()
    for ext in ("a", "so"):
        with pytest.raises(SalGenError, match="libSAL_Test.so.* not found"):
            builder("cpp").check_libraries()
        (tmp_path / "lib" / f"libSAL_Test.{ext}").touch()
    builder("cpp").check_libraries()
