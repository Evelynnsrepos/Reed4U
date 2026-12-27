"""Read4U: a high-quality, on-device screen reader."""
__version__ = "0.1.0"  # keep in step with pyproject.toml; the Flatpak copies the package without metadata

import os
import sys

# pythonw, which the Windows icons use, has no output at all, and progress bars of downloads crash on that.
# READ4U_LOG names a file for it, to find out what went wrong
if sys.stdout is None:
    sys.stdout = open(os.environ.get("READ4U_LOG", os.devnull), "a", buffering=1, encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.environ.get("READ4U_LOG", os.devnull), "a", buffering=1, encoding="utf-8")

# AMD's ROCm keeps a processor core busy for as long as a voice is loaded, unless its profiler hook is off
os.environ.setdefault("HSA_TOOLS_DISABLE_REGISTER", "1")
