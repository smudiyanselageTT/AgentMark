add_library(agentmark_common
  src/timer.cpp
  src/output.cpp
  src/checksum.cpp
  src/simd_detect.cpp
)
target_include_directories(agentmark_common PUBLIC
  ${CMAKE_CURRENT_SOURCE_DIR}/include
)
target_link_libraries(agentmark_common PUBLIC)
