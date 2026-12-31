# Service Abstraction Layer package

Provides tools to turn ts_xml interface description into C++, Java and
LabView interfaces. Turns XMLs with the interface description into Avro schemas and language bindings.
Without going into details, it can be said binding for the following primitives are generated:

* **Telemetry** messages that a SAL component writes at regular intervals, e.g.
 to report data that varies continuously or slowly over time. Examples include
 measured temperatures and encoder readings.

* **Events** messages that a SAL component writes when an event occurs, such as
  a change in discrete state. Examples include reporting a new commanded
  telescope target position, and reporting that the dome shutter is open,
  closed or moving. Log messages are also written as events.

* **Commands** messages that a SAL component reads and acts on. Examples
  include command to start shutter opening.

[LSE-70](https://ls.st/LSE-70) provides more details, particularly starting at
chapter 3.2.4.

# Installing on docker image

On lsstts/develop-env container, run the following:

```bash
cd ts_sal
setup -r .
scons
scons install declare
```

# Installing outside of the container

## Dependencies

* **avro-src-1.11.1** for Avro to generate C++, Java and LabView interfaces
* **libcurl4-openssl-devel
* **libavro-devel
* **libjansson-devel
* **cmake
* **g++
* **maven-3.9.2
* **libboost-devel
* **libboost-filesystem-devel
* **libboost-iostreams-devel
* **libboost-program-options-devel
* **libboost-system-devel

**The following works with Kafka compiled for AlmaLinux:8.**

On a almaLinux:8 docker image, run the following as root:

```bash
yum -y update
yum -y install git python3 which make java-1.8.0-openjdk-devel
```

## Usage

To get needed github projects and setup environment variables, do:

```bash
git clone https://github.com/lsst-ts/ts_sal
source ts_sal/setup.env
```

You will need then populate ts_sal/test directory with XML schema:

```bash
git clone https://github.com/lsst-ts/ts_xml
cp ts_xml/python/lsst/ts/xml/data/sal_interfaces/*.xml ts_sal/test
cp ts_xml/python/lsst/ts/xml/data/sal_interfaces/MTMount/*.xml ts_sal/test
```

### Generator

`salgeneratorKafka` (in `bin/`) is a thin launcher for the Python package
`python/lsst/ts/sal` (Python >= 3.10 and Jinja2 required); it replaces the
former TCL scripts. Arguments are an unordered list of subsystem names and
commands, e.g. `salgeneratorKafka Test Script validate`. `validate` stores the
parsed interface in `$SAL_WORK_DIR/avro-templates/<component>_model.json`, which
all later steps read. Unit tests: `pytest tests`.

The tools can also be installed with pip. `ts_xml` is not on PyPI, so install
it first. `rpm` uses files from the ts_sal checkout and `apidoc` writes to it, so
use an editable install (or set `TS_SAL_DIR` to the checkout):

```bash
pip install -e ts_xml
pip install -e ts_sal
```

### C++

For C++ development, install gcc-c++ and CMake (>= 3.18):

```bash
yum install -y gcc-c++ cmake
```

To generate and build the C++ interface of a SAL component (where `<component_name>` is the name of a SAL component, e.g. `MTMount`):

```bash
cd ts_sal/test
salgeneratorKafka <component_name> validate
salgeneratorKafka <component_name> sal cpp   # generate sources + CMake project, build
salgeneratorKafka <component_name> lib       # build and install into $SAL_WORK_DIR
```

`sal cpp` writes one CMake project per interface,
`$SAL_WORK_DIR/<component_name>/cpp/CMakeLists.txt`, and builds it in
`<component_name>/cpp/build`. The SAL library is compiled once and all test
programs (`sacpp_<component_name>_*`) link against it; they are placed where the
former Makefiles put them. Add `fastest` to only generate the sources and the
CMake project. `lib` installs `lib/libSAL_<component_name>.{so,a}`, the headers
into `include/` and a CMake package into `lib/cmake/SAL_<component_name>/`, so
other projects can use:

```cmake
find_package(SAL_MTMount REQUIRED)
target_link_libraries(my_csc PRIVATE SAL::MTMount)   # or SAL::MTMount_static
```

Dependencies (librdkafka++, avro-cpp, libschemaregistry) are found through
their CMake packages, pkg-config or the standard library paths (see
`python/lsst/ts/sal/data/cmake/SALDependencies.cmake`). Extra configure arguments are passed
via `SAL_CMAKE_ARGS`; CMake also honours `CMAKE_TOOLCHAIN_FILE`, `CC`/`CXX`,
`CMAKE_PREFIX_PATH`, and build parallelism comes from
`CMAKE_BUILD_PARALLEL_LEVEL` (or `MAKEFLAGS`). For example, to cross compile:

```bash
export SAL_CMAKE_ARGS="-DCMAKE_TOOLCHAIN_FILE=/path/to/toolchain.cmake"
salgeneratorKafka MTVMS validate
salgeneratorKafka MTVMS sal cpp
salgeneratorKafka MTVMS lib
```

Add `-DSAL_BUILD_SHARED=OFF` when a static dependency (such as
`libschemaregistry.a`) is not compiled with `-fPIC`, and
`-DSAL_BUILD_TESTS=OFF` to build only the library.

The C++ unit tests are a CMake project as well:

```bash
cmake -S cpp_tests -B cpp_tests/build
cmake --build cpp_tests/build --target junit   # or: --target run
```

### Java

To generate Java libraries for a SAL component (where `<component_name>` is the name of a SAL component, e.g. `MTMount`):

```bash
cd  ts_sal/test
salgeneratorKafka <component_name> validate
salgeneratorKafka <component_name> sal java
salgeneratorKafka <component_name> maven
```

To run Java unit tests:

```bash
salgeneratorKafka Test validate
salgeneratorKafka Test sal java
salgeneratorKafka Test maven
salgeneratorKafka Script validate
salgeneratorKafka Script sal java
salgeneratorKafka Script maven
cd ts_sal/java_tests
mvn test
```


### LabView

The `labview` command is not available with the Kafka SAL: the LabVIEW
low-level interface generator (`genshmemlabview`) was written for OpenSplice
DDS shared memory and was never ported.

### API documentation and RPMs

Both commands need the output of the earlier steps in `$SAL_WORK_DIR`:

```bash
salgeneratorKafka <component_name> apidoc     # after validate, sal cpp
salgeneratorKafka <component_name> rpm        # after validate, sal cpp, lib (and sal java, maven)
```

`apidoc` needs Doxygen and writes to
`ts_sal/doc/_build/html/apiDocumentation/SAL_<component_name>`. `rpm` needs
`rpmbuild` and a JDK, and writes to `$SAL_WORK_DIR/rpmbuild/RPMS`.

## Kafka Consumer Group Naming

SAL Kafka C++ clients use SALOBJ-compatible consumer group naming, derived
automatically from the `CSC_identity` and `target_csc_name` set at construction:

- **Self-related topics** (identity matches target CSC): `<user@host>-<Target CSC>-<random>`
  - `SAL_MTMount()` or `SAL_MTMount(1)` → `saluser@hostname-MTMount-abc123def456789`
- **Cross-CSC consumption** (identity differs from target CSC): `<Owning CSC>-<Target CSC>-<random>`
  - `SAL_MTMount(1, "MTPtg")` → `MTPtg-MTMount-abc123def456789`
