"""texturestream 核心 API（初始未实现，仅标准库）。"""


class TextureStream:
    def __init__(self, budget):
        """构造"""
        raise NotImplementedError

    def request(self, tex, size, prio):
        """请求"""
        raise NotImplementedError

    def resident(self):
        """驻留集合"""
        raise NotImplementedError
