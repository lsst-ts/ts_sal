"""``salgeneratorKafka`` command line front end.

Keeps the historic interface: arguments are an unordered list of subsystem
names and option words, e.g.::

    salgeneratorKafka Test validate
    salgeneratorKafka sal cpp Test
    salgeneratorKafka generate cpp MTM1M3 version=2

Steps run in a fixed order regardless of the order of the words.
"""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

from .config import OPTION_WORDS, Config
from .log import SalGenError, print_error, set_verbose, stdlog
from .model import Interface
from .sysdict import SystemDictionary

USAGE = """SAL generatorKafka tool (Kafka) - Usage :

	{prog} subsystem (command [args] ...)

   where command may be

		generate - all steps to generate SAL wrappers for specified language
		validate - check the XML Telemetry/Command/LogEvent definitions
		sal      - generate SAL wrappers for specified language : cpp, java
		apidoc   - generate interface documentation for the specified language : cpp, java
		lib      - build (CMake) and install the shared library
		labview  - generate LabVIEW low-level interface
		maven    - generate a maven project
		rpm      - generate runtime RPM
		fastest  - with 'sal cpp': only generate sources, do not build
		verbose  - be more verbose ;-)
"""


def _step(module: str, func: str):
    mod = importlib.import_module(f".{module}", __package__)
    return getattr(mod, func)


def parse_args(argv: list[str]) -> tuple[set[str], list[str], str]:
    rel_version = ""
    if argv and argv[-1].startswith("version="):
        rel_version = argv[-1][len("version=") :]
        argv = argv[:-1]
    options = {a.lower() for a in argv if a.lower() in OPTION_WORDS}
    subsystems = [a for a in argv if a.lower() not in OPTION_WORDS]
    return options, subsystems, rel_version


def check_subsystems(config: Config, sysdict: SystemDictionary, subsystems: list[str]) -> None:
    for name in subsystems:
        if name == "python":
            raise SalGenError("python API generation no longer supported  - use ts_salobj")
        if name not in sysdict:
            raise SalGenError(
                f"Subsystem not defined - {config.sal_interfaces_dir}/SALSubsystems.xml does not "
                f"include the {name} subsystem, please check spelling, or add it",
                3,
            )
        if not list((config.sal_interfaces_dir / name).glob(f"{name}_*.xml")):
            stdlog(
                f"WARNING - Generics only: {config.sal_interfaces_dir} has no XML definition files "
                f"for the {name} subsystem. Including generics only."
            )


def run(config: Config, subsystems: list[str]) -> None:
    sysdict = SystemDictionary(config.sal_interfaces_dir)
    check_subsystems(config, sysdict, subsystems)
    opts = config.options
    langs = {"cpp", "java", "labview"} & opts

    (config.work_dir / "include").mkdir(parents=True, exist_ok=True)
    (config.work_dir / "lib").mkdir(parents=True, exist_ok=True)
    stdlog(f"SAL generator - {config.sal_version}")
    stdlog(f"XMLVERSION = {config.xml_version}")

    if "generate" in opts:
        if not langs:
            raise SalGenError("generate option requires a language choice, cpp/java/labview", 6)
        opts |= {"validate", "sal", "lib"}
        if "java" in opts:
            opts.add("maven")
        if "labview" in opts:
            opts.add("cpp")

    if "html" in opts:
        stdlog("WARNING : html option is deprecated, please use the apidoc option in future")
        return

    if "validate" in opts:
        validate = _step("validate", "validate")
        for subsys in subsystems:
            validate(config, sysdict, subsys)

    if "apidoc" in opts:
        apidoc = _step("apidoc", "run_apidoc")
        apidoc(config, sysdict, subsystems, upload="upload" in opts)
        return

    if "sal" in opts:
        if not {"cpp", "java"} & opts:
            raise SalGenError("sal option requires a language choice, cpp/java", 6)
        for subsys in subsystems:
            iface = Interface.load(config, subsys)
            if "cpp" in opts:
                programs = _step("cpp", "generate_sal_cpp")(config, sysdict, iface)
                _step("build", "build_sal_cpp")(config, sysdict, iface, programs)
            if "java" in opts:
                _step("java", "generate_sal_java")(config, sysdict, iface)

    if "maven" in opts:
        for subsys in subsystems:
            _step("maven", "run_maven")(config, sysdict, Interface.load(config, subsys))

    if "lib" in opts:
        for subsys in subsystems:
            _step("build", "build_lib")(config, sysdict, subsys)

    if "rpm" in opts:
        for subsys in subsystems:
            _step("rpm", "run_rpm")(config, sysdict, Interface.load(config, subsys))

    if "labview" in opts:
        for subsys in subsystems:
            _step("labview", "generate_labview")(config, sysdict, Interface.load(config, subsys))

    stdlog(f"SALVERSION = {config.sal_version}")
    stdlog(f"XMLVERSION = {config.xml_version}")
    stdlog(f"SAL_WORK_DIR = {config.work_dir}")
    stdlog(f"LSST_KAFKA_PREFIX = {config.kafka_prefix}")


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    prog = Path(sys.argv[0]).name
    if len(argv) < 2:
        print(USAGE.format(prog=prog))
        return 2
    options, subsystems, rel_version = parse_args(argv)
    try:
        config = Config.from_env(options, rel_version)
        set_verbose(config.verbose)
        run(config, subsystems)
    except SalGenError as err:
        print_error(err)
        return err.code
    return 0


if __name__ == "__main__":
    sys.exit(main())
