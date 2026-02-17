# Common library unit tests
add_executable(test_common common/test_common.cpp)
target_link_libraries(test_common PRIVATE agentmark_common GTest::gtest GTest::gtest_main)
target_include_directories(test_common PRIVATE ${CMAKE_SOURCE_DIR}/benchmarks/common/include)
# Test registered from top-level CMakeLists.txt so CTest discovers it
