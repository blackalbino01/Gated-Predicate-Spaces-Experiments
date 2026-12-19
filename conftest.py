"""Make the oracles importable, and the framework when it is a sibling checkout."""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

try:
    import gps  # noqa: F401
except ModuleNotFoundError:
    sys.path.insert(0, str(HERE.parent / "gated-predicate-spaces"))
