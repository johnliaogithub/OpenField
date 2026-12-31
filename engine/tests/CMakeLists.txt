include(FetchContent)
FetchContent_Declare(
  catch2
  GIT_REPOSITORY https://github.com/catchorg/Catch2.git
  GIT_TAG v3.7.1
)
FetchContent_MakeAvailable(catch2)

add_executable(openfield_tests
  test_version.cpp
  test_formation.cpp
  test_world_movement.cpp
  test_combat.cpp
  test_world_combat.cpp
  test_morale.cpp
  test_determinism.cpp
  test_fatigue.cpp
  test_crowding.cpp
  test_charge.cpp
)
target_link_libraries(openfield_tests PRIVATE openfield_core Catch2::Catch2WithMain)

add_test(NAME openfield_tests COMMAND openfield_tests)
