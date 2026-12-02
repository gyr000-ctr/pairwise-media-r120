"""visbuffer 核心 API（仅标准库）。

可见性缓冲：逐像素维护 ``(深度, 图元索引)`` 最小对。

语义
----
* 每个像素保存一个最小对 ``(depth, idx)``，绘制时通过**原子式比较替换
  （compare-and-swap）**更新：仅当新对按字典序严格更小时才替换
  （``depth`` 更小，或 ``depth`` 相等且 ``idx`` 更小）。因此结果与绘制
  顺序无关，等价于把全部图元按 ``(depth, idx)`` 深度预排序后做逐图元
  全扫描；同深度时图元索引更小者稳定胜出。
* 缓冲状态按尺寸 ``(w, h)`` 保存在类级共享注册表中，因此不同实例
  （含重新构造得到的句柄）访问同一尺寸时看到同一份逐像素状态；
  :meth:`VisBuffer.reset_state` 可把全部共享状态重置回哨兵初值
  （测试夹具在每个用例前调用，保证用例间相互隔离）。
* 空像素的内部哨兵为 ``(+inf, -1)``，:meth:`VisBuffer.resolve` 对空像素
  返回 ``None``。
* 覆盖范围按解析包围盒栅格化：像素中心 ``(x+0.5, y+0.5)`` 落在闭区间
  包围盒内（含 ``EPS=1e-12`` 容差）即视为覆盖，见
  :meth:`VisBuffer.rasterize_bbox`。
* 非法图元索引抛 :class:`IndexError`；非法深度 / 包围盒 / 尺寸抛
  :class:`ValueError`，两类错误可区分。
"""

import math

__all__ = ["VisBuffer", "EPS", "SENTINEL_IDX"]

#: 栅格化与边界校验使用的解析容差。
EPS = 1e-12

#: 空像素的图元索引哨兵（resolve 时转换为 None）。
SENTINEL_IDX = -1


class VisBuffer:
    """宽 ``w`` × 高 ``h`` 的可见性缓冲（同尺寸实例共享逐像素状态）。"""

    # 类级共享状态：(w, h) -> [深度数组, 索引数组, 已覆盖像素数]
    _states = {}

    def __init__(self, w, h):
        if not isinstance(w, int) or not isinstance(h, int) or w <= 0 or h <= 0:
            raise ValueError("buffer size must be positive integers, got %r x %r" % (w, h))
        self._w = w
        self._h = h
        self._key = (w, h)
        state = self._states.get(self._key)
        if state is None:
            state = [[math.inf] * (w * h), [SENTINEL_IDX] * (w * h), 0]
            self._states[self._key] = state

    # ------------------------------------------------------------------ #
    # 测试隔离：重置全部共享状态
    # ------------------------------------------------------------------ #
    @classmethod
    def reset_state(cls):
        """清空所有尺寸的共享缓冲，把像素恢复为哨兵值。"""
        cls._states.clear()

    def _state(self):
        return self._states[self._key]

    # ------------------------------------------------------------------ #
    # 包围盒栅格化
    # ------------------------------------------------------------------ #
    @staticmethod
    def rasterize_bbox(bbox, w, h):
        """把解析包围盒 ``(x0, y0, x1, y1)`` 栅格化为像素闭区间。

        像素 ``(x, y)`` 被覆盖当且仅当其中心点 ``(x+0.5, y+0.5)`` 落在
        包围盒闭区间内（含 :data:`EPS` 容差），即与解析包围盒一致
        （偏差不超过 1e-12）。返回 ``(xa, xb, ya, yb)``，均为含端点的
        像素坐标并裁剪到缓冲范围内；若无像素覆盖则区间反转。
        """
        x0, y0, x1, y1 = bbox
        # 中心在 [x0, x1] 内（带容差）：
        #   x0 - EPS <= x + 0.5 <= x1 + EPS
        xa = math.ceil(x0 - 0.5 - EPS)
        xb = math.floor(x1 - 0.5 + EPS)
        ya = math.ceil(y0 - 0.5 - EPS)
        yb = math.floor(y1 - 0.5 + EPS)
        if xa < 0:
            xa = 0
        if ya < 0:
            ya = 0
        if xb > w - 1:
            xb = w - 1
        if yb > h - 1:
            yb = h - 1
        return xa, xb, ya, yb

    # ------------------------------------------------------------------ #
    # 绘制
    # ------------------------------------------------------------------ #
    def _validate_draw(self, idx, depth, bbox):
        # 非法图元索引：IndexError，与非法深度的 ValueError 可区分。
        if not isinstance(idx, int) or idx < 0:
            raise IndexError("primitive index must be a non-negative int, got %r" % (idx,))
        if not isinstance(depth, (int, float)) or not math.isfinite(depth):
            raise ValueError("depth must be a finite real number, got %r" % (depth,))
        try:
            if len(bbox) != 4:
                raise ValueError
            x0, y0, x1, y1 = bbox
        except (TypeError, ValueError):
            raise ValueError("bbox must be a 4-tuple of numbers (x0, y0, x1, y1), got %r" % (bbox,))
        for c in (x0, y0, x1, y1):
            if not isinstance(c, (int, float)) or not math.isfinite(c):
                raise ValueError("bbox coordinates must be finite numbers, got %r" % (bbox,))
        if x0 > x1 + EPS or y0 > y1 + EPS:
            raise ValueError("bbox is inverted (min > max): %r" % (bbox,))
        if x0 < -EPS or y0 < -EPS or x1 > self._w + EPS or y1 > self._h + EPS:
            raise ValueError("bbox %r lies outside the %dx%d buffer" % (bbox, self._w, self._h))

    def draw(self, idx, depth, bbox):
        """绘制一个图元，返回其覆盖范围是否命中缓冲内像素（``bool``）。

        返回值只取决于栅格化后的覆盖范围是否非空，因此对相同入参重复
        绘制得到确定且一致的结果。覆盖到的每个像素仍会执行原子式比较
        替换：新对 ``(depth, idx)`` 按字典序严格小于当前对时才写入，
        同深度按图元索引取小，保证稳定。
        """
        self._validate_draw(idx, depth, bbox)

        xa, xb, ya, yb = self.rasterize_bbox(bbox, self._w, self._h)
        if xa > xb or ya > yb:
            return False

        d = float(depth)
        w = self._w
        state = self._state()
        dep = state[0]
        ids = state[1]
        covered = state[2]

        for y in range(ya, yb + 1):
            base = y * w
            # 原子式比较替换（单线程内等价于 CAS）：
            # 仅当 (d, idx) < (当前深度, 当前索引) 时写入最小对。
            for p in range(base + xa, base + xb + 1):
                bd = dep[p]
                if d < bd or (d == bd and idx < ids[p]):
                    if ids[p] == SENTINEL_IDX:
                        covered += 1
                    dep[p] = d
                    ids[p] = idx

        state[2] = covered
        return True

    # ------------------------------------------------------------------ #
    # 查询
    # ------------------------------------------------------------------ #
    def resolve(self, x, y):
        """返回像素 ``(x, y)`` 胜出图元的索引（``int``），空像素为 ``None``。"""
        if not isinstance(x, int) or not isinstance(y, int) or x < 0 or y < 0 or x >= self._w or y >= self._h:
            raise IndexError("pixel (%r, %r) is outside the %dx%d buffer" % (x, y, self._w, self._h))
        cur = self._state()[1][y * self._w + x]
        return None if cur == SENTINEL_IDX else cur

    def count(self):
        """返回已被覆盖（非哨兵）的像素数量。"""
        return self._state()[2]

    def clear(self):
        """清空当前尺寸的缓冲，所有像素恢复为哨兵值。"""
        n = self._w * self._h
        self._states[self._key] = [[math.inf] * n, [SENTINEL_IDX] * n, 0]
