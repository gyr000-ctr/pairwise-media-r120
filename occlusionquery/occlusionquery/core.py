"""occlusionquery 核心 API（初始未实现，仅标准库）。"""


class OcclusionQuery:
    def __init__(self, delay):
        """构造"""
        raise NotImplementedError

    def issue(self, frame, box):
        """发起"""
        raise NotImplementedError

    def result(self, frame, id):
        """读结果"""
        raise NotImplementedError
