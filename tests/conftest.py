import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "examples"), str(ROOT / "plugins" / "medallion")]

from pilot import make


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "revenue"
    make(root)
    return root
