"""OpenField: an RL environment simulating tactical-level medieval battlefields."""

from ._openfield_core import version as _core_version

__version__ = "0.0.1"


def core_version() -> str:
    """Return the version string reported by the compiled C++ simulation core."""
    return _core_version()
