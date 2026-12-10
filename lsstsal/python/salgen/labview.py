"""``labview`` step: LabVIEW low-level interface - not available with Kafka.

``salgeneratorKafka`` sourced ``$SAL_DIR/genshmemlabview.tcl`` here, but that
generator only survives in ``lsstsal/scripts/deprecated/``: it is built on the
DDS tool chain (it reads ``idl-templates/validated/sal/sal_<subsys>.idl``,
emits OpenSplice shared-memory monitor code and DDS Makefiles), none of which
the Kafka SAL produces. The TCL step therefore always aborted with
``couldn't read file ".../genshmemlabview.tcl"``. Rather than porting dead
code, the step fails with an explanatory error (same exit status 1).
"""

from __future__ import annotations

from .config import Config
from .log import SalGenError
from .model import Interface
from .sysdict import SystemDictionary

__all__ = ["generate_labview"]


def generate_labview(config: Config, sysdict: SystemDictionary, iface: Interface) -> None:
    raise SalGenError(
        f"LabVIEW low-level interface generation is not available for {iface.subsys}: "
        "it was implemented only for the DDS based SAL (lsstsal/scripts/deprecated/genshmemlabview.tcl) "
        "and has no Kafka equivalent"
    )
