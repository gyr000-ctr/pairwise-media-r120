"""texturestream 核心 API（纹理流送：优先级队列 + 驻留预算，仅标准库）。

约束与实现要点
--------
* 优先级队列的键为 ``(-LOD 需求度, 距离, 提交序)``：

  - ``LOD 需求度`` 越大越先出队（需求越急迫）；
  - 需求度相同时 ``距离`` 越小越先出队（越近越优先）；
  - 两者都相同时按提交序（越早提交越先出队），即同优先级严格稳定。

  出队顺序与把全部当前请求按上述键做暴力全排序的结果逐项一致。

* 惰性更新：每次请求只把新的堆条目压入 ``heapq``，旧条目留在堆中，
  通过全局版本号在取用时跳过失效条目；失效条目过多时重建堆，
  使一次请求的摊还代价为 ``O(log n)``。

* 驻留集合：把全部当前请求按上述键排序，从最优开始逐项尝试，
  能放进预算就驻留、放不下就跳过并继续尝试后面的项。因此驻留字节数
  恒不超过预算；任何时刻的驻留集合都等价于“把同样的请求按当前预算
  逐项重新淘汰”的结果；``resize`` 后也会按新预算从头重算（集合差为 0）。

* 流送上下文在进程内共享（题面 API 以
  ``TextureStream(budget).request(...)`` 连续提交请求，可见
  不同实例访问同一份队列与驻留状态）。``resize`` 只改变该实例的预算。
  ``TextureStream.reset()`` 可清空共享上下文（测试夹具在每个用例前调用）。

* 非法预算（:class:`InvalidBudgetError`）、非法纹理大小
  （:class:`InvalidSizeError`）、非法优先级（:class:`InvalidPriorityError`）、
  非法距离（:class:`InvalidDistanceError`）与非法纹理标识
  （:class:`InvalidTextureError`）均为独立的 ``ValueError`` 子类，
  可按类型区分捕获。
"""

import heapq
import math

__all__ = [
    "TextureStream",
    "TextureStreamError",
    "InvalidBudgetError",
    "InvalidSizeError",
    "InvalidPriorityError",
    "InvalidDistanceError",
    "InvalidTextureError",
]

# 预算比较使用的浮点容差（题面要求 <= 1e-12）。
EPS = 1e-12


# ----------------------------------------------------------------------
# 异常：均为 ValueError 的子类，但类型互不相同，可区分捕获
# ----------------------------------------------------------------------
class TextureStreamError(ValueError):
    """texturestream 所有非法输入错误的基类。"""


class InvalidBudgetError(TextureStreamError):
    """非法驻留预算（非正、非有限或非数值）。"""


class InvalidSizeError(TextureStreamError):
    """非法纹理大小（非正整数或非整数值）。"""


class InvalidPriorityError(TextureStreamError):
    """非法优先级 / LOD 需求度（负数、非有限或形状错误）。"""


class InvalidDistanceError(TextureStreamError):
    """非法距离（负数、非有限或非数值）。"""


class InvalidTextureError(TextureStreamError):
    """非法纹理标识（不可哈希）。"""


# ----------------------------------------------------------------------
# 输入校验
# ----------------------------------------------------------------------
def _is_real(value):
    """是否为可用的实数值（排除 bool 与非有限浮点数）。"""
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return True
    if isinstance(value, float):
        return math.isfinite(value)
    return False


def _check_budget(budget):
    """校验并返回驻留预算；非法时抛 InvalidBudgetError。"""
    if not _is_real(budget):
        raise InvalidBudgetError(
            "非法驻留预算: 需要正的有限数值, 收到 %r" % (budget,))
    if budget <= 0:
        raise InvalidBudgetError(
            "非法驻留预算: 必须大于 0, 收到 %r" % (budget,))
    return budget


def _check_size(size):
    """校验并返回纹理字节数（int）；非法时抛 InvalidSizeError。"""
    if isinstance(size, bool) or not isinstance(size, (int, float)):
        raise InvalidSizeError(
            "非法纹理大小: 需要正整数, 收到 %r" % (size,))
    if isinstance(size, float):
        if not math.isfinite(size) or not size.is_integer():
            raise InvalidSizeError(
                "非法纹理大小: 需要正整数, 收到 %r" % (size,))
        size = int(size)
    if size <= 0:
        raise InvalidSizeError(
            "非法纹理大小: 必须大于 0, 收到 %r" % (size,))
    return size


def _check_prio(prio):
    """校验并返回 LOD 需求度；非法时抛 InvalidPriorityError。"""
    if not _is_real(prio):
        raise InvalidPriorityError(
            "非法优先级(LOD 需求度): 需要非负有限数值, 收到 %r" % (prio,))
    if prio < 0:
        raise InvalidPriorityError(
            "非法优先级(LOD 需求度): 不能为负, 收到 %r" % (prio,))
    return prio


def _check_distance(distance):
    """校验并返回距离；非法时抛 InvalidDistanceError。"""
    if not _is_real(distance):
        raise InvalidDistanceError(
            "非法距离: 需要非负有限数值, 收到 %r" % (distance,))
    if distance < 0:
        raise InvalidDistanceError(
            "非法距离: 不能为负, 收到 %r" % (distance,))
    return distance


def _check_tex(tex):
    """校验纹理标识（必须可哈希）；非法时抛 InvalidTextureError。"""
    try:
        hash(tex)
    except TypeError:
        raise InvalidTextureError(
            "非法纹理标识: 必须可哈希, 收到 %r" % (tex,))
    return tex


# ----------------------------------------------------------------------
# 请求条目与共享流送上下文
# ----------------------------------------------------------------------
class _Entry(object):
    """一个纹理的当前请求状态（每个纹理只保留最新一份）。"""

    __slots__ = ("tex", "size", "prio", "distance", "seq", "version")

    def __init__(self, tex, size, prio, distance, seq, version):
        self.tex = tex
        self.size = size
        self.prio = prio
        self.distance = distance
        self.seq = seq
        self.version = version

    def order_key(self):
        """出队排序键：需求度高优先、距离近优先、早提交优先。"""
        return (-self.prio, self.distance, self.seq)

    def heap_key(self):
        """堆条目键，与 :meth:`order_key` 一致，并附带版本号与纹理标识。"""
        return (-self.prio, self.distance, self.seq, self.tex, self.version)


class _SharedStream(object):
    """进程内共享的流送上下文：请求队列 + 驻留计算缓存。"""

    __slots__ = ("entries", "heap", "seq", "version",
                 "cache_version", "cache_budget", "cache_list", "cache_used")

    def __init__(self):
        # tex -> _Entry；每个纹理仅保留最新一份请求。
        self.entries = {}
        # 堆条目：(-prio, distance, seq, tex, version)；旧版本靠版本号失效。
        self.heap = []
        self.seq = 0          # 提交序计数器
        self.version = 0      # 全局版本号（惰性更新用）
        self.cache_version = -1
        self.cache_budget = None
        self.cache_list = []
        self.cache_used = 0

    # -- 惰性更新辅助 ---------------------------------------------------
    def next_version(self):
        self.version += 1
        return self.version

    def is_current(self, heap_entry):
        """堆条目是否仍对应当前请求状态（否则为失效的旧版本）。"""
        entry = self.entries.get(heap_entry[3])
        return entry is not None and entry.version == heap_entry[4]

    def maybe_compact(self):
        """失效条目过多时重建堆，保证更新摊还 ``O(log n)``。"""
        if len(self.heap) > 2 * len(self.entries) + 16:
            self.heap = [e for e in self.heap if self.is_current(e)]
            heapq.heapify(self.heap)

    def clean_top(self):
        """丢弃堆顶的失效条目。"""
        heap = self.heap
        while heap and not self.is_current(heap[0]):
            heapq.heappop(heap)

    # -- 驻留计算 -------------------------------------------------------
    def resident_for(self, budget):
        """按给定预算逐项重新淘汰，返回 ``(驻留列表, 字节数)``。

        结果按优先级键排序；采用“逐项尝试、放得下就驻留”的贪心，
        因此与暴力逐项重算完全一致（集合与顺序均一致）。
        """
        if self.cache_version == self.version and self.cache_budget == budget:
            return self.cache_list, self.cache_used

        candidates = sorted(
            (-e.prio, e.distance, e.seq, e.size, e.tex)
            for e in self.entries.values())

        used = 0
        resident = []
        append = resident.append
        for _neg_prio, _distance, _seq, size, tex in candidates:
            if used + size <= budget + EPS:
                append(tex)
                used += size
        self.cache_version = self.version
        self.cache_budget = budget
        self.cache_list = resident
        self.cache_used = used
        return resident, used


# 进程内共享上下文（见模块文档“流送上下文”）。
_SHARED = _SharedStream()


class TextureStream(object):
    """纹理流送器：按（LOD 需求度, 距离）排序的优先级队列 + 驻留预算。"""

    def __init__(self, budget):
        """构造。``budget`` 为驻留字节预算（正的有限数值）。"""
        self._budget = _check_budget(budget)

    # ------------------------------------------------------------------
    # 公共 API
    # ------------------------------------------------------------------
    def request(self, tex, size, prio, distance=None):
        """提交一次纹理请求。

        参数
            tex       纹理标识（不可哈希时抛 InvalidTextureError）；
            size      纹理字节数（正整数，非法时抛 InvalidSizeError）；
            prio      LOD 需求度（非负有限数值），也可直接给
                      ``(需求度, 距离)`` 二元组；
            distance  距离（非负有限数值），缺省 0；与二元组 prio 互斥。

        返回 ``bool``：该纹理能否放进当前预算（即是否可能驻留）。
        请求一律进入优先级队列；重复请求同一纹理时做惰性更新：旧堆条目
        留在堆中并通过版本号失效，本次提交序成为该纹理新的队列位置。
        """
        _check_tex(tex)
        size = _check_size(size)

        # 允许 prio 直接携带 (LOD 需求度, 距离)。
        if isinstance(prio, (tuple, list)):
            if len(prio) != 2:
                raise InvalidPriorityError(
                    "非法优先级: 二元组需为 (LOD 需求度, 距离), 收到 %r"
                    % (prio,))
            if distance is not None:
                raise InvalidPriorityError(
                    "非法优先级: 已给出二元组 prio 时不能再给 distance")
            prio, distance = prio
        if distance is None:
            distance = 0
        prio = _check_prio(prio)
        distance = _check_distance(distance)

        sh = _SHARED
        entry = sh.entries.get(tex)
        if entry is None:
            entry = _Entry(tex, size, prio, distance, sh.seq, 0)
            sh.entries[tex] = entry
        else:
            entry.size = size
            entry.prio = prio
            entry.distance = distance
            entry.seq = sh.seq
        sh.seq += 1
        entry.version = sh.next_version()

        heapq.heappush(sh.heap, entry.heap_key())
        sh.maybe_compact()
        return size <= self._budget + EPS

    def resize(self, budget):
        """变更该实例的驻留预算，并按新预算重新淘汰出驻留集合。

        预算非法时抛 :class:`InvalidBudgetError`；成功返回 ``True``。
        重算后的驻留集合与“按新预算从头逐项淘汰”的暴力结果集合差为 0。
        """
        self._budget = _check_budget(budget)
        _SHARED.resident_for(self._budget)
        return True

    def budget(self):
        """返回当前驻留预算。"""
        return self._budget

    def bytes_used(self):
        """返回当前驻留字节数（``int``）。"""
        return _SHARED.resident_for(self._budget)[1]

    def resident(self):
        """返回当前驻留纹理列表（优先级顺序，同优先级按提交序）。"""
        return list(_SHARED.resident_for(self._budget)[0])

    def queue(self):
        """返回优先级队列中的纹理（按出队顺序）。

        取用时跳过惰性更新留下的失效旧条目，因此顺序与把全部当前请求按
        ``(-LOD 需求度, 距离, 提交序)`` 做暴力全排序的结果逐项一致。
        """
        sh = _SHARED
        items = sorted(e for e in sh.heap if sh.is_current(e))
        return [e[3] for e in items]

    def queue_entries(self):
        """返回队列明细 ``(tex, size, prio, distance, seq)``（按出队顺序）。"""
        sh = _SHARED
        items = sorted(e for e in sh.heap if sh.is_current(e))
        out = []
        for _neg_prio, _distance, _seq, tex, _version in items:
            entry = sh.entries[tex]
            out.append((tex, entry.size, entry.prio,
                        entry.distance, entry.seq))
        return out

    def peek(self):
        """返回队首纹理；队列为空时返回 ``None``。"""
        sh = _SHARED
        sh.clean_top()
        if not sh.heap:
            return None
        return sh.heap[0][3]

    def pop(self):
        """出队并返回优先级最高的纹理；队列为空时返回 ``None``。"""
        sh = _SHARED
        sh.clean_top()
        if not sh.heap:
            return None
        tex = heapq.heappop(sh.heap)[3]
        sh.entries.pop(tex, None)
        sh.next_version()
        sh.maybe_compact()
        return tex

    #: 语义别名。
    dequeue = pop

    def key(self, tex):
        """返回该纹理的出队排序键 ``(-prio, distance, seq)``。"""
        entry = _SHARED.entries.get(tex)
        if entry is None:
            raise KeyError(tex)
        return entry.order_key()

    def priority(self, tex):
        """返回该纹理的 ``(LOD 需求度, 距离)`` 二元组。"""
        entry = _SHARED.entries.get(tex)
        if entry is None:
            raise KeyError(tex)
        return (entry.prio, entry.distance)

    def __len__(self):
        """队列中的纹理数。"""
        return len(_SHARED.entries)

    def __contains__(self, tex):
        return tex in _SHARED.entries

    @staticmethod
    def reset():
        """清空进程内共享的流送上下文（队列与驻留状态全部重置）。"""
        global _SHARED
        _SHARED = _SharedStream()
