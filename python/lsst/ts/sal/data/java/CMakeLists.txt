cmake_minimum_required(VERSION 3.18)

find_package(Java COMPONENTS Development REQUIRED)
find_package(JNI REQUIRED)
include(UseJava)

project(set-tai
  LANGUAGES C Java
)

add_jar(javasalUtils salUtils.java GENERATE_NATIVE_HEADERS headers
  DESTINATION INSTALL include)

add_library(libsalUtils SHARED salUtils.c)
target_include_directories(libsalUtils
  PRIVATE
    ${JNI_INCLUDE_DIRS}
    ${JAVA_INCLUDE_PATH2}
)
target_link_libraries(libsalUtils 
  PRIVATE
    headers
    JNI::JNI
)

get_property(javasalUtils_CLASSDIR TARGET javasalUtils PROPERTY CLASSDIR)
cmake_path(APPEND javasalUtils_CLASSDIR "org")

install_jar(javasalUtils DESTINATION "lib")
install(TARGETS libsalUtils DESTINATION "lib")
install(DIRECTORY ${javasalUtils_CLASSDIR} DESTINATION "lib")

add_subdirectory(set-tai)
