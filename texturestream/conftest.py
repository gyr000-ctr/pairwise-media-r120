import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))


@pytest.fixture(autouse=True)
def _fresh_texturestream():
    """每个用例前清空共享流送上下文，避免用例间状态泄漏。

    可见用例会为每个断言新建 ``TextureStream``，它们共享同一份队列/驻留
    状态，因此在单个用例内的多次调用之间不能重置；只在用例边界重置。
    """
    try:
        import texturestream
    except ImportError:      # 仅在导入失败时跳过，不影响收集阶段报错
        yield
        return
    reset = getattr(texturestream.TextureStream, "reset", None)
    if reset is not None:
        reset()
    yield
