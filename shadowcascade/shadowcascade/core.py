"""shadowcascade 核心 API（初始未实现，仅标准库）。"""


class ShadowCascade:
    def __init__(self, levels, near, far):
        """构造"""
        raise NotImplementedError

    def split(self, i):
        """分层距离"""
        raise NotImplementedError

    def density(self, i):
        """密度比"""
        raise NotImplementedError
