# Catch2 tests of the generated SAL C++ libraries (Test and Script).
#
# Needs the libraries built and installed into $SAL_WORK_DIR first:
#   salgeneratorKafka Test Script validate
#   salgeneratorKafka Test Script sal cpp
#   salgeneratorKafka Test Script lib
# then:
#   cmake -S cpp_tests -B cpp_tests/build
#   cmake --build cpp_tests/build                 # compile
#   cmake --build cpp_tests/build --target run    # run all tests
#   cmake --build cpp_tests/build --target junit  # run, write cpp_tests/<test>.xml

cmake_minimum_required(VERSION 3.18)
project(ts_sal_cpp_tests LANGUAGES CXX)

if(NOT CMAKE_CXX_STANDARD)
  set(CMAKE_CXX_STANDARD 17)
endif()

if(NOT DEFINED SAL_WORK_DIR)
  set(SAL_WORK_DIR "$ENV{SAL_WORK_DIR}")
endif()
if(NOT SAL_WORK_DIR)
  message(FATAL_ERROR "Set SAL_WORK_DIR (environment or -DSAL_WORK_DIR=...)")
endif()
list(PREPEND CMAKE_PREFIX_PATH "${SAL_WORK_DIR}")

find_package(Catch2 3 REQUIRED)
# The SAL libraries are installed into $SAL_WORK_DIR, a host directory: look
# there first without re-rooting it into a cross-compilation sysroot.
foreach(_sal SAL_Test SAL_Script)
  find_package(${_sal} QUIET PATHS "${SAL_WORK_DIR}" NO_DEFAULT_PATH NO_CMAKE_FIND_ROOT_PATH)
  if(NOT ${_sal}_FOUND)
    find_package(${_sal} REQUIRED)
  endif()
endforeach()

file(GLOB TEST_SOURCES CONFIGURE_DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/test_*.cpp")

set(run_commands "")
set(junit_commands "")
foreach(src ${TEST_SOURCES})
  get_filename_component(name ${src} NAME_WE)
  add_executable(${name} ${src})
  target_compile_options(${name} PRIVATE
    $<$<CXX_COMPILER_ID:GNU,Clang>:-fpermissive -Wall -Wno-switch -Wno-format -Wno-write-strings>)
  # static SAL libraries: the tests then run without LD_LIBRARY_PATH
  target_link_libraries(${name} PRIVATE Catch2::Catch2WithMain SAL::Test_static SAL::Script_static)
  list(APPEND run_commands COMMAND ${CMAKE_COMMAND} -E echo "[RUN] ${name}" COMMAND $<TARGET_FILE:${name}>)
  list(APPEND junit_commands COMMAND $<TARGET_FILE:${name}> -r junit -o "${CMAKE_CURRENT_SOURCE_DIR}/${name}.xml")
endforeach()

add_custom_target(run ${run_commands} USES_TERMINAL VERBATIM)
add_custom_target(junit ${junit_commands} USES_TERMINAL VERBATIM)
