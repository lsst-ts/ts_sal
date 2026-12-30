add_executable(set-tai)

target_sources(set-tai
  PRIVATE
    set-tai.c
)

install(
  TARGETS set-tai
  RUNTIME
)
