"""分层包围盒近似、精确像素统计与保守遮挡判定。"""

import random

import pytest

import occlusionquery as oq
from occlusionquery import (
    OcclusionQuery,
    build_bvh,
    rasterize,
    visible_pixels_bvh,
    visible_pixels_exact,
    visible_pixels_brute,
)


def _random_rects(rng, n, width, height):
    rects = []
    for _ in range(n):
        x0 = rng.randrange(0, width)
        y0 = rng.randrange(0, height)
        x1 = rng.randrange(x0, width + 1)
        y1 = rng.randrange(y0, height + 1)
        if x1 == x0:
            x1 = min(width, x0 + 1)
        if y1 == y0:
            y1 = min(height, y0 + 1)
        rects.append((x0, y0, x1, y1))
    return rects


def test_bvh_matches_exact_and_brute_force():
    """近似判定与精确像素统计一致（≤1e-12），并与逐像素暴力参照三方对齐。"""
    rng = random.Random(20261203)
    max_diff = 0
    checked = 0
    for _ in range(40):
        width = rng.randint(8, 32)
        height = rng.randint(8, 32)
        rects = _random_rects(rng, rng.randint(1, 40), width, height)
        tree = build_bvh(rects)
        for q_index, q_rect in enumerate(rects):
            v_bvh = visible_pixels_bvh(tree, rects, q_index, q_rect)
            v_exact = visible_pixels_exact(rects, q_index, q_rect)
            v_brute = visible_pixels_brute(rects, q_index, q_rect)
            assert v_bvh == v_brute
            assert v_exact == v_brute
            max_diff = max(max_diff, abs(v_bvh - v_exact))
            checked += 1
    assert checked > 100
    assert max_diff <= 1e-12
    assert max_diff == 0  # 整数集合运算，实际误差恒为 0


def test_bvh_matches_exact_large_scene():
    rng = random.Random(42)
    width = height = 512
    rects = _random_rects(rng, 400, width, height)
    tree = build_bvh(rects)
    for q_index in range(0, len(rects), 7):
        q_rect = rects[q_index]
        v_bvh = visible_pixels_bvh(tree, rects, q_index, q_rect)
        v_exact = visible_pixels_exact(rects, q_index, q_rect)
        assert abs(v_bvh - v_exact) <= 1e-12


def test_conservative_never_marks_visible_as_occluded_per_box():
    """逐盒可测：任何还有可见像素的盒子，保守判定都不得判为遮挡。"""
    rng = random.Random(7)
    for _ in range(30):
        width = height = 24
        rects = _random_rects(rng, rng.randint(2, 25), width, height)
        tree = build_bvh(rects)
        for q_index, q_rect in enumerate(rects):
            visible = visible_pixels_brute(rects, q_index, q_rect)
            occluded = visible_pixels_bvh(tree, rects, q_index, q_rect) == 0
            # occluded => 真实可见像素确实为 0；可见 => 绝不会判遮挡
            assert occluded == (visible == 0)


def test_full_cover_is_occluded_partial_cover_stays_visible():
    rects = [
        (2, 2, 8, 8),       # 大遮挡物
        (3, 3, 7, 7),       # 被完全包含 -> 遮挡
        (6, 6, 10, 10),     # 只被部分覆盖 -> 仍可见
        (10, 10, 11, 11),   # 与 r2 角点相切（半开区间，无重叠）-> 可见
    ]
    tree = build_bvh(rects)
    assert visible_pixels_bvh(tree, rects, 1, rects[1]) == 0
    assert visible_pixels_bvh(tree, rects, 2, rects[2]) == 16 - 4
    assert visible_pixels_bvh(tree, rects, 3, rects[3]) == 1


def test_painter_order_only_earlier_boxes_occlude():
    rects = [(0, 0, 4, 4), (1, 1, 3, 3)]
    tree = build_bvh(rects)
    # 先下发的大盒看不到任何后来者 -> 完全可见
    assert visible_pixels_bvh(tree, rects, 0, rects[0]) == 16
    # 后下发的小盒被大盒盖住 -> 0
    assert visible_pixels_bvh(tree, rects, 1, rects[1]) == 0


def test_float_box_conservative_rasterization():
    # 覆盖像素格即计入：[0.2, 2.8] 吸附为 [0, 3)，共 3 个格
    assert rasterize((0.2, 0.2, 2.8, 2.8), 16, 16) == (0, 0, 3, 3)
    # 整数坐标保持不变
    assert rasterize((1, 2, 5, 6), 16, 16) == (1, 2, 5, 6)
    # 吸附结果与精确路径一致
    rects = [rasterize(b, 16, 16) for b in
             [(0.0, 0.0, 5.5, 5.5), (1.1, 1.1, 4.4, 4.4)]]
    tree = build_bvh(rects)
    assert visible_pixels_bvh(tree, rects, 1, rects[1]) == \
        visible_pixels_exact(rects, 1, rects[1])
    assert visible_pixels_bvh(tree, rects, 1, rects[1]) == 0


def test_api_approximate_equals_exact_path():
    rng = random.Random(99)
    for _ in range(10):
        q1 = OcclusionQuery(2, width=32, height=32)
        q2 = OcclusionQuery(2, width=32, height=32)
        boxes = _random_rects(rng, rng.randint(5, 20), 32, 32)
        ids1, ids2 = [], []
        for b in boxes:
            ids1.append(q1.issue(0, b))
            ids2.append(q2.issue(0, b))
        for a, b in zip(ids1, ids2):
            assert q1.result(2, a) == q2.result_exact(2, b)


def test_is_occluded_conservative_and_non_consuming():
    q = OcclusionQuery(1, width=16, height=16)
    a = q.issue(0, (0, 0, 6, 6))
    b = q.issue(0, (1, 1, 5, 5))   # 完全被盖
    c = q.issue(0, (4, 4, 9, 9))   # 部分被盖
    assert q.is_occluded(1, a) is False
    assert q.is_occluded(1, b) is True
    assert q.is_occluded(1, c) is False
    # is_occluded 不消费结果，result 仍可正常出队
    assert q.result(1, a) == 36
    assert q.result(1, b) == 0
    assert q.result(1, c) == 25 - 4
    # 未知 id 的空查询按"无可见像素"处理
    assert q.is_occluded(2, 999) is True
