# SALDependencies.cmake - locate the third party libraries the generated SAL
# C++ code needs and expose them as one INTERFACE target, SAL::Dependencies.
#
# Used by the per-interface CMake projects written by salgeneratorKafka and by
# the SAL_<subsystem>Config.cmake files installed with them.
#
# Every dependency is looked up through its CMake package first, then through
# pkg-config, then as a plain library. Nothing is hard coded to a path, so the
# usual CMake mechanisms work, including for cross compilation:
#   CMAKE_TOOLCHAIN_FILE / CMAKE_SYSROOT / CMAKE_FIND_ROOT_PATH
#   CMAKE_PREFIX_PATH (or <Package>_DIR, e.g. schemaregistry_DIR)
#   PKG_CONFIG_PATH / PKG_CONFIG_SYSROOT_DIR
#
# Supported packages:
#   librdkafka      RdKafka::rdkafka++ (CMake) | rdkafka++ (pkg-config)
#   avro-cpp        avro-cpp::avrocpp (upstream >= 1.12) | avro-cpp (pkg-config) |
#                   library avrocpp | AvroCpp::avrocpp (legacy package)
#   schemaregistry  schemaregistry::schemaregistry (CMake, with its absl, cpr,
#                   OpenSSL and nlohmann_json dependencies) | libschemaregistry
#                   found as a library (static archive deps linked explicitly)
#   Boost           headers only, optional (older avro-cpp headers need them)
#
# Set SAL_EXTRA_LINK_LIBRARIES to append anything else (e.g. static archives'
# dependencies such as snappy;sasl2;lz4 when linking a static librdkafka).

include_guard(GLOBAL)

set(SAL_EXTRA_LINK_LIBRARIES "" CACHE STRING "Additional libraries linked into every SAL library")

find_package(Threads REQUIRED)
find_package(PkgConfig QUIET)

function(_sal_pkg_config target module)
  if(PKG_CONFIG_FOUND)
    string(REPLACE ":" "_" target_var "${target}")
    pkg_check_modules(_SAL_PC_${target_var} QUIET IMPORTED_TARGET GLOBAL ${module})
    if(_SAL_PC_${target_var}_FOUND)
      add_library(${target} ALIAS PkgConfig::_SAL_PC_${target_var})
    endif()
  endif()
endfunction()

function(_sal_plain_library target library header)
  string(REPLACE ":" "_" target_var "${target}")
  find_library(_SAL_LIB_${target_var} NAMES ${library})
  find_path(_SAL_INC_${target_var} NAMES ${header})
  if(_SAL_LIB_${target_var} AND _SAL_INC_${target_var})
    add_library(${target} UNKNOWN IMPORTED GLOBAL)
    set_target_properties(${target} PROPERTIES
      IMPORTED_LOCATION "${_SAL_LIB_${target_var}}"
      INTERFACE_INCLUDE_DIRECTORIES "${_SAL_INC_${target_var}}")
  endif()
endfunction()

# ------------------------------------------------------------------ librdkafka
if(NOT TARGET SAL::rdkafka++)
  find_package(RdKafka CONFIG QUIET)
  if(TARGET RdKafka::rdkafka++)
    add_library(SAL::rdkafka ALIAS RdKafka::rdkafka)
    add_library(SAL::rdkafka++ ALIAS RdKafka::rdkafka++)
  else()
    _sal_pkg_config(SAL::rdkafka rdkafka)
    _sal_pkg_config(SAL::rdkafka++ rdkafka++)
  endif()
  if(NOT TARGET SAL::rdkafka++)
    _sal_plain_library(SAL::rdkafka rdkafka librdkafka/rdkafkacpp.h)
    _sal_plain_library(SAL::rdkafka++ rdkafka++ librdkafka/rdkafkacpp.h)
  endif()
  if(NOT TARGET SAL::rdkafka++)
    message(FATAL_ERROR "SAL: librdkafka++ not found (tried RdKafka CMake package, pkg-config rdkafka++, library rdkafka++)")
  endif()
endif()

# -------------------------------------------------------------------- avro-cpp
if(NOT TARGET SAL::avrocpp)
  find_package(avro-cpp CONFIG QUIET)
  if(TARGET avro-cpp::avrocpp)
    add_library(SAL::avrocpp ALIAS avro-cpp::avrocpp)
  else()
    _sal_pkg_config(SAL::avrocpp avro-cpp)
  endif()
  if(NOT TARGET SAL::avrocpp)
    _sal_plain_library(SAL::avrocpp avrocpp avro/Specific.hh)
  endif()
  if(NOT TARGET SAL::avrocpp)
    # Older avro releases install "AvroCpp"; tried last because some
    # distributions ship it referencing a missing bin/avrogencpp, which
    # CMake treats as a fatal error.
    find_package(AvroCpp CONFIG QUIET)
    if(TARGET AvroCpp::avrocpp)
      add_library(SAL::avrocpp ALIAS AvroCpp::avrocpp)
    endif()
  endif()
  if(NOT TARGET SAL::avrocpp)
    message(FATAL_ERROR "SAL: avro-cpp not found (tried avro-cpp CMake package, pkg-config avro-cpp, library avrocpp, AvroCpp CMake package)")
  endif()
endif()

# -------------------------------------------------------------- schemaregistry
if(NOT TARGET SAL::schemaregistry)
  # The schemaregistry package references absl::, OpenSSL:: and cpr:: targets
  # without finding them itself, so look them up first.
  find_package(absl CONFIG QUIET)
  find_package(OpenSSL QUIET)
  find_package(cpr CONFIG QUIET)
  find_package(nlohmann_json CONFIG QUIET)
  find_package(schemaregistry CONFIG QUIET)
  if(TARGET schemaregistry::schemaregistry)
    add_library(SAL::schemaregistry INTERFACE IMPORTED GLOBAL)
    target_link_libraries(SAL::schemaregistry INTERFACE schemaregistry::schemaregistry)
    if(TARGET nlohmann_json::nlohmann_json)
      target_link_libraries(SAL::schemaregistry INTERFACE nlohmann_json::nlohmann_json)
    endif()
  else()
    # No CMake package: a libschemaregistry archive installed in a standard
    # location. Its vcpkg-built static dependencies reference each other, so
    # they are linked inside a --start-group/--end-group.
    find_library(_SAL_SCHEMAREGISTRY_LIB NAMES schemaregistry)
    find_path(_SAL_SCHEMAREGISTRY_INC NAMES schemaregistry/rest/ClientConfiguration.h)
    if(_SAL_SCHEMAREGISTRY_LIB AND _SAL_SCHEMAREGISTRY_INC)
      set(_sal_sr_deps "")
      if(PKG_CONFIG_FOUND)
        pkg_check_modules(_SAL_ABSL QUIET absl_flat_hash_map absl_raw_hash_set absl_strings absl_status)
        if(_SAL_ABSL_FOUND)
          list(APPEND _sal_sr_deps ${_SAL_ABSL_LINK_LIBRARIES})
        endif()
      endif()
      foreach(_lib cpr curl z bz2 lzma zstd)
        find_library(_SAL_SR_${_lib} NAMES ${_lib})
        if(_SAL_SR_${_lib})
          list(APPEND _sal_sr_deps "${_SAL_SR_${_lib}}")
        endif()
      endforeach()
      add_library(SAL::schemaregistry INTERFACE IMPORTED GLOBAL)
      target_include_directories(SAL::schemaregistry INTERFACE "${_SAL_SCHEMAREGISTRY_INC}")
      target_link_libraries(SAL::schemaregistry INTERFACE
        "-Wl,--start-group" "${_SAL_SCHEMAREGISTRY_LIB}" ${_sal_sr_deps} "-Wl,--end-group")
      if(TARGET OpenSSL::Crypto)
        target_link_libraries(SAL::schemaregistry INTERFACE OpenSSL::SSL OpenSSL::Crypto)
      endif()
    else()
      message(FATAL_ERROR "SAL: libschemaregistry not found (tried schemaregistry CMake package and library schemaregistry)")
    endif()
  endif()
endif()

# ------------------------------------------------------------- aggregate target
if(NOT TARGET SAL::Dependencies)
  add_library(SAL::Dependencies INTERFACE IMPORTED GLOBAL)
  target_link_libraries(SAL::Dependencies INTERFACE
    SAL::rdkafka SAL::rdkafka++ SAL::avrocpp SAL::schemaregistry Threads::Threads ${CMAKE_DL_LIBS})
  find_package(Boost CONFIG QUIET)
  if(TARGET Boost::headers)
    target_link_libraries(SAL::Dependencies INTERFACE Boost::headers)
  endif()
  if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
    target_link_libraries(SAL::Dependencies INTERFACE rt)
  endif()
  if(SAL_EXTRA_LINK_LIBRARIES)
    target_link_libraries(SAL::Dependencies INTERFACE ${SAL_EXTRA_LINK_LIBRARIES})
  endif()
endif()
