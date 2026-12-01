"""visbuffer 核心 API（初始未实现，仅标准库）。"""


class VisBuffer:
    def __init__(self, w, h):
        """构造"""
        raise NotImplementedError

    def draw(self, idx, depth, bbox):
        """绘制"""
        raise NotImplementedError

    def resolve(self, x, y):
        """取值"""
        raise NotImplementedError
