"""Unit tests of the salgen core. Run: pytest tests

Tests that need ts_xml run only when TS_XML_DIR points at a checkout.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from lsst.ts.sal.salgen.cli import parse_args
from lsst.ts.sal.salgen.cpptypes import CppProgram
from lsst.ts.sal.salgen.build import _unique_targets
from lsst.ts.sal.salgen.log import SalGenError
from lsst.ts.sal.salgen.model import Interface, TopicDef, avro_method, get_alias
from lsst.ts.sal.salgen.validate import _tcl_incr, topic_url, validate_enumeration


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
    from lsst.ts.sal.salgen.sysdict import SystemDictionary

    base = Path(os.environ["TS_XML_DIR"]) / "python/lsst/ts/xml/data/sal_interfaces"
    sd = SystemDictionary(base)
    assert sd["Test"].keyed
    assert ("1", "any") in sd["Test"].index_enumeration
    assert not sd["ATDome"].keyed
    assert "command_start" in sd["Test"].generics_used
