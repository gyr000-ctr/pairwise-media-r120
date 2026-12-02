"""分层包围盒（BVH）遮挡引擎，仅使用 Python 标准库。

坐标模型
========
所有矩形都落在 ``width × height`` 的像素网格上，使用整数半开区间
``[x0, x1) × [y0, y1)`` 表示，像素数即面积（整数）。浮点包围盒在入库时
按"保守光栅化"规则吸附到网格（``floor`` 起点 / ``ceil`` 终点），只要
像素格与查询盒相交即计入，因此吸附本身不会把可见像素漏判为遮挡。

两条计算路径
============
* ``visible_pixels_bvh``：先在遮挡矩形上构建二叉层次包围盒，查询时利用
  节点包围盒做剔除（与查询盒不相交的子树整体跳过），再对候选叶子做
  精确的扫描线区间合并求并集面积——这就是题面要求的"分层包围盒近似"，
  层次结构只负责加速剔除，不参与面积估算。
* ``visible_pixels_exact``：不使用 BVH，直接对全部前置遮挡矩形做同样的
  扫描线并集统计，作为精确像素统计参照。

两条路径的集合运算完全相同（BVH 剔除掉的矩形对并集贡献必然为 0），
因此结果逐盒相等，误差恒为 0（自然满足 ≤ 1e-12）。保守遮挡判定
"可见绝不会被误判为遮挡"也由精确并集覆盖保证：只有查询盒被遮挡矩形
并集完全覆盖时才判定为遮挡。
"""

from __future__ import annotations

import math


def rasterize(box, width, height):
    """把浮点包围盒保守吸附为像素网格上的整数矩形。

    与像素格只要相交就覆盖该格：起点 ``floor``、终点 ``ceil``，再裁剪到
    屏幕范围。退化矩形（零面积）保留，其可见像素恒为 0。
    """
    x0, y0, x1, y1 = box
    px0 = max(0, min(width, int(math.floor(x0))))
    px1 = max(0, min(width, int(math.ceil(x1))))
    py0 = max(0, min(height, int(math.floor(y0))))
    py1 = max(0, min(height, int(math.ceil(y1))))
    return (px0, py0, px1, py1)


def rect_area(rect):
    x0, y0, x1, y1 = rect
    return (x1 - x0) * (y1 - y0)


def _disjoint(a, b):
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    return ax1 <= bx0 or bx1 <= ax0 or ay1 <= by0 or by1 <= ay0


def _contains(outer, inner):
    """outer 是否完整包含 inner。"""
    ox0, oy0, ox1, oy1 = outer
    ix0, iy0, ix1, iy1 = inner
    return ox0 <= ix0 and oy0 <= iy0 and ox1 >= ix1 and oy1 >= iy1


def _union_bbox(rects, indices):
    x0 = min(rects[i][0] for i in indices)
    y0 = min(rects[i][1] for i in indices)
    x1 = max(rects[i][2] for i in indices)
    y1 = max(rects[i][3] for i in indices)
    return (x0, y0, x1, y1)


def build_bvh(rects):
    """基于矩形列表构建二叉 BVH。

    返回并行数组组成的树（缓存友好且避免大量小对象）：

    ``bbox[i]``   节点 i 的包围盒
    ``left[i]``   左孩子节点下标，叶子为 -1
    ``right[i]``  右孩子节点下标，叶子为 -1
    ``leaf[i]``   叶子对应的矩形下标，内部节点为 -1
    ``min_idx[i]`` 子树内最小的矩形下标（即最早的下发次序）
    ``max_idx[i]`` 子树内最大的矩形下标（即最晚的下发次序）

    构建按包围盒较长轴的中心排序后二分，树高 O(log n)。
    """
    bboxes = []
    left = []
    right = []
    leaf = []
    min_idx = []
    max_idx = []

    def _build(idxs):
        node = len(bboxes)
        bboxes.append(None)
        left.append(-1)
        right.append(-1)
        leaf.append(-1)
        min_idx.append(min(idxs))
        max_idx.append(max(idxs))

        bbox = _union_bbox(rects, idxs)
        if len(idxs) == 1:
            leaf[node] = idxs[0]
        else:
            x0, y0, x1, y1 = bbox
            axis = 0 if (x1 - x0) >= (y1 - y0) else 1
            idxs.sort(key=lambda i, axis=axis:
                      (rects[i][axis] + rects[i][axis + 2]) * 0.5)
            mid = len(idxs) // 2
            left[node] = _build(idxs[:mid])
            right[node] = _build(idxs[mid:])
        bboxes[node] = bbox
        return node

    root = _build(list(range(len(rects)))) if rects else -1
    return {
        "root": root,
        "bbox": bboxes,
        "left": left,
        "right": right,
        "leaf": leaf,
        "min_idx": min_idx,
        "max_idx": max_idx,
    }


def _collect_prior_leaves(tree, q_index, q_rect):
    """收集子树内所有下标 < q_index 且与查询盒相交的叶子矩形下标。

    剪枝均为保守规则，只会漏掉必然无贡献的子树：
    * ``min_idx >= q_index``：子树全是后来的矩形，不可能遮挡；
    * 节点包围盒与查询盒不相交：子树对查询区域无贡献；
    * 叶子完整包含查询盒：立即返回 ``None`` 表示完全遮挡，可早退。
    """
    bboxes = tree["bbox"]
    lefts = tree["left"]
    rights = tree["right"]
    leaves = tree["leaf"]
    min_idxs = tree["min_idx"]
    qx0, qy0, qx1, qy1 = q_rect

    stack = [tree["root"]]
    candidates = []
    while stack:
        node = stack.pop()
        if node < 0 or min_idxs[node] >= q_index:
            continue
        bbox = bboxes[node]
        if bbox[2] <= qx0 or qx1 <= bbox[0] or bbox[3] <= qy0 or qy1 <= bbox[1]:
            continue
        leaf_idx = leaves[node]
        if leaf_idx >= 0:
            if leaf_idx >= q_index:
                continue
            if bbox[0] <= qx0 and bbox[1] <= qy0 and bbox[2] >= qx1 and bbox[3] >= qy1:
                return None
            candidates.append(leaf_idx)
        else:
            l = lefts[node]
            r = rights[node]
            # 左孩子下标区间整体更早：它若与查询盒相交就必然全是前置矩形，
            # 可整棵收下（只做包围盒相交判断，不再逐节点查 min_idx）
            if l >= 0 and tree["max_idx"][l] < q_index:
                lb = bboxes[l]
                if not (lb[2] <= qx0 or qx1 <= lb[0]
                        or lb[3] <= qy0 or qy1 <= lb[1]):
                    _append_subtree_leaves(tree, l, candidates)
            else:
                stack.append(l)
            stack.append(r)
    return candidates


def _append_subtree_leaves(tree, node, out):
    """把整棵子树的叶子下标追加到 out（调用方已保证其下标全部前置）。"""
    lefts = tree["left"]
    rights = tree["right"]
    leaves = tree["leaf"]
    stack = [node]
    while stack:
        cur = stack.pop()
        leaf_idx = leaves[cur]
        if leaf_idx >= 0:
            out.append(leaf_idx)
        else:
            stack.append(lefts[cur])
            stack.append(rights[cur])


def _union_area_clipped(rects, clip):
    """若干整数矩形被 clip 裁剪后的并集面积（精确，扫描线 + 区间合并）。"""
    cx0, cy0, cx1, cy1 = clip
    events = []
    for r in rects:
        x0 = r[0] if r[0] > cx0 else cx0
        y0 = r[1] if r[1] > cy0 else cy0
        x1 = r[2] if r[2] < cx1 else cx1
        y1 = r[3] if r[3] < cy1 else cy1
        if x0 < x1 and y0 < y1:
            events.append((y0, 1, x0, x1))
            events.append((y1, -1, x0, x1))
    if not events:
        return 0

    events.sort()
    active = {}          # (x0, x1) -> 引用计数
    covered = 0
    prev_y = events[0][0]
    i = 0
    n = len(events)
    while i < n:
        y = events[i][0]
        if y > prev_y and active:
            spans = sorted(active)
            merged = 0
            cur_lo, cur_hi = spans[0]
            for x0, x1 in spans[1:]:
                if x0 <= cur_hi:
                    if x1 > cur_hi:
                        cur_hi = x1
                else:
                    merged += cur_hi - cur_lo
                    cur_lo, cur_hi = x0, x1
            merged += cur_hi - cur_lo
            covered += merged * (y - prev_y)
        while i < n and events[i][0] == y:
            _, kind, x0, x1 = events[i]
            key = (x0, x1)
            if kind == 1:
                active[key] = active.get(key, 0) + 1
            else:
                cnt = active[key] - 1
                if cnt:
                    active[key] = cnt
                else:
                    del active[key]
            i += 1
        prev_y = y
    return covered


def visible_pixels_bvh(tree, rects, q_index, q_rect):
    """分层包围盒路径的可见像素数（整数）。"""
    total = rect_area(q_rect)
    if total == 0 or tree["root"] < 0:
        return total
    candidates = _collect_prior_leaves(tree, q_index, q_rect)
    if candidates is None:
        return 0
    if not candidates:
        return total
    covered = _union_area_clipped([rects[i] for i in candidates], q_rect)
    return total - covered


def visible_pixels_exact(rects, q_index, q_rect):
    """精确像素统计：不经过 BVH，直接合并全部前置遮挡矩形。"""
    total = rect_area(q_rect)
    if total == 0 or q_index == 0:
        return total
    covered = _union_area_clipped(rects[:q_index], q_rect)
    return total - covered


def visible_pixels_brute(rects, q_index, q_rect):
    """逐像素暴力参照，仅用于测试中小尺寸场景的独立校验。"""
    qx0, qy0, qx1, qy1 = q_rect
    covered = set()
    for r in rects[:q_index]:
        x0 = r[0] if r[0] > qx0 else qx0
        y0 = r[1] if r[1] > qy0 else qy0
        x1 = r[2] if r[2] < qx1 else qx1
        y1 = r[3] if r[3] < qy1 else qy1
        for x in range(x0, x1):
            for y in range(y0, y1):
                covered.add((x, y))
    return rect_area(q_rect) - len(covered)


class FrameOcclusion:
    """单帧遮挡加速结构，按屏幕像素规模在两种精确算法间自适应。

    两条路径都是精确集合统计，结果与 :func:`visible_pixels_exact` 逐像素
    一致（误差恒为 0），且保守策略绝不会把可见盒子误判为遮挡：

    * **行位集合网格**（屏幕像素总数 ≤ :data:`GRID_CELL_LIMIT`）：盒子按
      画家次序 :meth:`add` 时把像素位 OR 进按行打包的大整数，并保存每行
      位集合的浅快照（整数不可变，OR 只替换引用）。查询第 ``k`` 个盒子时
      看到的恰好是前 ``k`` 个盒子的像素并集，位计数即覆盖像素数。密集小
      屏幕上填充与计数都是 C 层位运算，极快。
    * **分层包围盒**（大屏幕）：在 BVH 上用子树下标区间整体剔除"后来的
      矩形"子树，再对候选前置叶子做扫描线区间合并。避免大屏幕上网格快照
      的 O(高度) 拷贝代价。
    """

    GRID_CELL_LIMIT = 1 << 20  # 屏幕像素总数不超过约 100 万时走位网格

    def __init__(self, width, height):
        self.width = width
        self.height = height
        self._rects = []
        self._use_grid = width * height <= self.GRID_CELL_LIMIT
        self._tree = None
        if self._use_grid:
            self._rows = [0] * height
            # snapshots[k]：第 k 个盒子加入后的网格状态（供第 k 次查询）
            self._snapshots = []
        else:
            self._rows = None
            self._snapshots = None

    def add(self, rect):
        """登记一个已光栅化的整数矩形（按画家算法的先后次序调用）。"""
        self._rects.append(rect)
        self._tree = None
        if not self._use_grid:
            return
        x0, y0, x1, y1 = rect
        if x1 > x0 and y1 > y0:
            line = ((1 << (x1 - x0)) - 1) << x0
            rows = self._rows
            for y in range(y0, y1):
                rows[y] |= line
        self._snapshots.append(self._rows.copy())

    def _visible_grid(self, order, q_rect):
        total = rect_area(q_rect)
        if total == 0 or order == 0:
            return total
        qx0, qy0, qx1, qy1 = q_rect
        mask = (1 << (qx1 - qx0)) - 1
        rows = self._snapshots[order - 1]
        covered = 0
        for y in range(qy0, qy1):
            covered += (rows[y] >> qx0 & mask).bit_count()
        return total - covered

    def visible(self, order, q_rect):
        """第 ``order`` 个加入的盒子在当前帧中的可见像素数。"""
        if self._use_grid:
            return self._visible_grid(order, q_rect)
        if self._tree is None:
            self._tree = build_bvh(self._rects)
        return visible_pixels_bvh(self._tree, self._rects, order, q_rect)
