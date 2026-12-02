"""occlusionquery 核心 API（仅标准库）。

遮挡查询语义
============
* ``issue(frame, box)`` 在 ``frame`` 帧发起一次包围盒遮挡查询，返回查询 id
  （该查询对象内的全局递增整数，从 0 开始）。
* 同一帧内，先发起的矩形按"画家算法"先入深度缓冲，只有**早于**本查询
  下发的矩形可能成为遮挡物；不同帧之间互不遮挡。
* 查询结果为可见像素数（整数）。保守策略下，只有查询盒被遮挡矩形并集
  **完全覆盖**时结果才为 0（即判定为遮挡），因此任何实际可见的盒子都
  不会被误判为遮挡——逐盒可测（见 tests/test_occlusion.py）。

延迟帧结果
==========
构造时给定 ``delay``（正整数）。在 ``frame`` 帧发起的查询，最早只能在
``frame + delay`` 帧读取。读取由内部单调时钟驱动：每次 ``result`` /
``ready`` / ``is_occluded`` 携带的帧号必须不小于之前出现过的帧号，
否则按"乱序读取"抛 :class:`OutOfOrderReadError`；未到可读时间抛
:class:`ResultNotReadyError`。查询结果严格按帧号排队。

空查询（未发起过的 id）读取返回 0，且不消耗任何队列状态。

错误区分
========
非法延迟 → :class:`InvalidDelayError`；非法帧号 → :class:`InvalidFrameError`；
非法包围盒 → :class:`InvalidBoxError`；乱序/过早读取 →
:class:`OutOfOrderReadError` / :class:`ResultNotReadyError`。四类问题各有
独立异常类型，且仍分别继承自 ``ValueError`` / ``RuntimeError``，可区分
亦可按基类捕获。
"""

from __future__ import annotations

from . import bvh as _bvh


class OcclusionQueryError(Exception):
    """本模块所有异常的公共基类。"""


class InvalidDelayError(OcclusionQueryError, ValueError):
    """非法帧延迟参数（必须为正整数）。"""


class InvalidFrameError(OcclusionQueryError, ValueError):
    """非法帧号（必须为非负整数，且不得回退）。"""


class InvalidBoxError(OcclusionQueryError, ValueError):
    """非法包围盒（必须是 4 元素数值序列，起点 ≤ 终点且落在屏幕内）。"""


class OutOfOrderReadError(OcclusionQueryError, RuntimeError):
    """读取帧号回退，破坏按帧号排队的读取顺序。"""


class ResultNotReadyError(OcclusionQueryError, RuntimeError):
    """结果尚未经过 delay 帧延迟，暂不可读。"""


class _QueryEntry:
    __slots__ = ("id", "frame", "order", "rect", "consumed")

    def __init__(self, qid, frame, order, rect):
        self.id = qid
        self.frame = frame
        self.order = order          # 本帧内的下发次序
        self.rect = rect
        self.consumed = False


class OcclusionQuery:
    """分层包围盒近似 + 延迟帧结果的遮挡查询。

    参数
    ----
    delay:
        结果可读所需的帧数，``frame`` 帧发起的查询最早在
        ``frame + delay`` 帧可读。必须为正整数。
    width, height:
        屏幕像素网格尺寸，正整数。默认 256。
    """

    def __init__(self, delay, width=256, height=256):
        if isinstance(delay, bool) or not isinstance(delay, int) or delay <= 0:
            raise InvalidDelayError(
                "delay 必须为正整数（frame + delay 帧后结果才可读）")
        if isinstance(width, bool) or not isinstance(width, int) or width <= 0:
            raise InvalidDelayError("width 必须为正整数")
        if isinstance(height, bool) or not isinstance(height, int) or height <= 0:
            raise InvalidDelayError("height 必须为正整数")

        self._delay = delay
        self._width = width
        self._height = height

        self._next_id = 0
        self._entries = {}          # id -> _QueryEntry
        self._frames = {}           # frame -> [entry, ...]（按下发顺序）
        self._frame_order = []      # 帧号按首次下发顺序排列（单调递增）
        self._unconsumed = {}       # frame -> 该帧尚未消费的查询数
        self._head_pos = 0          # 队列头在 _frame_order 中的位置
        self._pending = 0           # 尚未消费的查询总数
        self._accel = {}            # frame -> FrameOcclusion（BVH + 占用网格）
        # 下发流与读取流各有一个单调时钟：issue 的帧号与 result/ready 的
        # 帧号分别单调不减，互不阻塞（先批量发起、再延迟统一读取是合法用法）。
        self._issue_clock = 0
        self._read_clock = 0

    # ------------------------------------------------------------------ #
    # 校验辅助
    # ------------------------------------------------------------------ #
    @staticmethod
    def _check_frame(frame):
        if isinstance(frame, bool) or not isinstance(frame, int) or frame < 0:
            raise InvalidFrameError("帧号必须为非负整数，收到 %r" % (frame,))

    def _check_box(self, box):
        if isinstance(box, (str, bytes)):
            raise InvalidBoxError("包围盒必须是 4 个数值 (x0, y0, x1, y1)")
        try:
            if len(box) != 4:
                raise InvalidBoxError(
                    "包围盒必须恰好包含 4 个数值 (x0, y0, x1, y1)，"
                    "收到 %r" % (box,))
            nums = tuple(box)
        except TypeError:
            raise InvalidBoxError(
                "包围盒必须是 4 元素序列 (x0, y0, x1, y1)，收到 %r" % (box,))
        for v in nums:
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise InvalidBoxError("包围盒坐标必须为数值，收到 %r" % (box,))
            if v != v or v in (float("inf"), float("-inf")):
                raise InvalidBoxError("包围盒坐标必须有限，收到 %r" % (box,))
        x0, y0, x1, y1 = nums
        if x1 < x0 or y1 < y0:
            raise InvalidBoxError(
                "包围盒起点不得大于终点 (x0 <= x1, y0 <= y1)，收到 %r" % (box,))
        if not (0.0 <= x0 <= self._width and 0.0 <= x1 <= self._width
                and 0.0 <= y0 <= self._height and 0.0 <= y1 <= self._height):
            raise InvalidBoxError(
                "包围盒越界：屏幕尺寸 %dx%d，收到 %r"
                % (self._width, self._height, box))
        return nums

    # ------------------------------------------------------------------ #
    # 元信息
    # ------------------------------------------------------------------ #
    @property
    def _head_frame(self):
        """尚未消费完的最早帧；全部消费完为 None。"""
        if self._head_pos < len(self._frame_order):
            return self._frame_order[self._head_pos]
        return None

    def delay(self):
        """返回构造时设定的延迟帧数。"""
        return self._delay

    def pending(self):
        """返回尚未读取（消费）的查询数量。"""
        return self._pending

    # ------------------------------------------------------------------ #
    # 内部：每帧的加速结构
    # ------------------------------------------------------------------ #
    def _frame_accel(self, frame):
        """返回该帧的加速结构（issue 时已增量构建，读取直接查询）。"""
        accel = self._accel.get(frame)
        if accel is None:
            # 理论上 issue 路径一定会创建；兜底以支持空帧直接读取
            accel = _bvh.FrameOcclusion(self._width, self._height)
            self._accel[frame] = accel
        return accel

    # ------------------------------------------------------------------ #
    # 发起查询
    # ------------------------------------------------------------------ #
    def issue(self, frame, box):
        """在 ``frame`` 帧发起一次遮挡查询，返回查询 id（非负整数）。

        帧号必须非负且不得早于之前发起过的帧——查询结果按帧号排队。
        """
        self._check_frame(frame)
        if frame < self._issue_clock:
            raise InvalidFrameError(
                "乱序发起：帧 %d 早于已发起帧 %d，帧号必须单调不减"
                % (frame, self._issue_clock))
        raw = self._check_box(box)
        rect = _bvh.rasterize(raw, self._width, self._height)

        qid = self._next_id
        self._next_id += 1
        if frame not in self._frames:
            self._frames[frame] = []
            self._frame_order.append(frame)
            self._unconsumed[frame] = 0
        order = len(self._frames[frame])
        entry = _QueryEntry(qid, frame, order, rect)
        self._entries[qid] = entry
        self._frames[frame].append(entry)
        self._unconsumed[frame] += 1
        self._pending += 1
        # 即时并入帧加速结构：网格按画家次序增量维护快照，BVH 标记为脏
        accel = self._accel.get(frame)
        if accel is None:
            accel = _bvh.FrameOcclusion(self._width, self._height)
            self._accel[frame] = accel
        accel.add(rect)

        if frame > self._issue_clock:
            self._issue_clock = frame
        return qid

    # ------------------------------------------------------------------ #
    # 读取
    # ------------------------------------------------------------------ #
    def _advance_read_clock(self, frame):
        self._check_frame(frame)
        if frame < self._read_clock:
            raise OutOfOrderReadError(
                "乱序读取：当前帧 %d 小于已读取帧 %d，查询结果必须按帧号排队"
                % (frame, self._read_clock))
        self._read_clock = frame

    def ready(self, frame):
        """在当前读取帧 ``frame`` 上，待读批次是否已到可读时间，返回 ``bool``。

        有待读查询时，以队列头（最早发起）批次的可读时间
        ``head_frame + delay`` 为准；没有任何待读查询时，退化为
        ``frame >= delay``（空查询对象在第 ``delay`` 帧起视为就绪）。
        不消费任何结果，读取帧号回退按乱序读取报错。
        """
        self._advance_read_clock(frame)
        head = self._head_frame
        threshold = head if head is not None else 0
        return bool(threshold + self._delay <= frame)

    def _compute(self, entry, exact):
        q_rect = entry.rect
        if exact:
            # 参照路径：不经 BVH/网格，直接对全部前置矩形做扫描线并集
            prior = [e.rect for e in self._frames[entry.frame][:entry.order]]
            return _bvh.visible_pixels_exact(prior, entry.order, q_rect)
        # 主路径：分层包围盒剔除 + 精确像素占用网格（内部持有矩形列表）
        return self._frame_accel(entry.frame).visible(entry.order, q_rect)

    def _read(self, frame, qid, exact):
        self._advance_read_clock(frame)
        entry = self._entries.get(qid)
        if entry is None:
            # 空查询返回 0，不改变队列状态与时钟之外的任何东西
            return 0
        if entry.consumed:
            raise OutOfOrderReadError(
                "查询 id=%d 的结果已被读取，结果只允许按队列出队一次" % qid)
        if frame < entry.frame + self._delay:
            raise ResultNotReadyError(
                "查询 id=%d 发起于帧 %d，延迟 %d，最早可读帧为 %d，"
                "当前仅到帧 %d"
                % (qid, entry.frame, self._delay,
                   entry.frame + self._delay, frame))
        # 队列头检查：更早帧批次还有未消费查询时，不得越过它读取
        head = self._head_frame
        if head is not None and entry.frame > head:
            raise OutOfOrderReadError(
                "乱序读取：帧 %d 的批次仍有未读结果，必须先按帧号读取" % head)

        value = self._compute(entry, exact)
        entry.consumed = True
        self._pending -= 1
        f = entry.frame
        self._unconsumed[f] -= 1
        while (self._head_pos < len(self._frame_order)
               and self._unconsumed[self._frame_order[self._head_pos]] == 0):
            self._head_pos += 1
        return value

    def result(self, frame, id):
        """在 ``frame`` 帧读取查询 ``id`` 的可见像素数（非负整数）。

        读取会消费该查询结果（每个查询只能取一次）。空查询（不存在的
        id）返回 0 且不改变队列状态。
        """
        return self._read(frame, id, exact=False)

    def result_exact(self, frame, id):
        """与 :meth:`result` 相同的队列语义，但走精确像素统计路径。

        用于验证"分层包围盒近似与精确统计一致（≤1e-12）"。
        """
        return self._read(frame, id, exact=True)

    def is_occluded(self, frame, id):
        """保守遮挡判定：结果为 0（完全被前置盒子覆盖）才算遮挡。

        只观察不消费，可与后续 :meth:`result` 联用。保证不会把可见盒子
        误判为遮挡。
        """
        self._advance_read_clock(frame)
        entry = self._entries.get(id)
        if entry is None:
            return True
        return self._compute(entry, exact=False) == 0
