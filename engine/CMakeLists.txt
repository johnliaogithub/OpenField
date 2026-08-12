find_package(Threads REQUIRED)

add_library(openfield_core STATIC
  src/version.cpp
  src/formation.cpp
  src/spatial_grid.cpp
  src/combat.cpp
  src/thread_pool.cpp
  src/world.cpp
)

target_link_libraries(openfield_core PUBLIC Threads::Threads)

target_include_directories(openfield_core PUBLIC
  ${CMAKE_CURRENT_SOURCE_DIR}/include
)

target_compile_features(openfield_core PUBLIC cxx_std_20)

# Linked into the pybind11 shared module in bindings/, so must be PIC.
set_target_properties(openfield_core PROPERTIES POSITION_INDEPENDENT_CODE ON)

if(OPENFIELD_ENABLE_SANITIZERS)
  target_compile_options(openfield_core PUBLIC -fsanitize=address,undefined -fno-omit-frame-pointer -g)
  target_link_options(openfield_core PUBLIC -fsanitize=address,undefined)
endif()
