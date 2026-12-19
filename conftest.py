"""Make the oracles importable, and the framework when it is a sibling checkout."""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

try:
    import gps  # noqa: F401
except ModuleNotFoundError:
    sibling = HERE.parent / "gated-predicate-spaces"
    if not sibling.is_dir():
        raise ModuleNotFoundError(
            "gps is not installed and no sibling checkout exists: "
            "pip install -e ../gated-predicate-spaces, or clone that repository beside this one"
        ) from None
    sys.path.insert(0, str(sibling))
