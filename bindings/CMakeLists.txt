find_package(pybind11 CONFIG REQUIRED)

pybind11_add_module(_openfield_core openfield_bindings.cpp)
target_link_libraries(_openfield_core PRIVATE openfield_core)

install(TARGETS _openfield_core LIBRARY DESTINATION openfield)
