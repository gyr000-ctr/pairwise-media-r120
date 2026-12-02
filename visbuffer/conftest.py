import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from visbuffer.core import VisBuffer  # noqa: E402


@pytest.fixture(autouse=True)
def _reset_visbuffer_state():
    """每个用例前重置类级共享缓冲，保证用例间相互隔离。"""
    VisBuffer.reset_state()
    yield
    VisBuffer.reset_state()
