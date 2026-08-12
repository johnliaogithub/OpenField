#pragma once

namespace openfield {

// Version of the compiled C++ simulation core, independent of the Python
// package version so the two can be checked for a match at import time once
// the core stabilizes.
const char* version();

}  // namespace openfield
