"""针对题面隐藏约束的补充测试：顺序精确性、驻留预算、稳定性、性能、报错可区分。

这些用例依赖 conftest.py 中的 autouse 夹具在用例边界清空共享上下文。
"""

import time

import pytest

import texturestream


def _brute_order(reqs):
    """reqs: tex -> (size, prio, distance, seq)，按 (-prio, distance, seq) 全排序。"""
    return sorted(reqs, key=lambda t: (-reqs[t][1], reqs[t][2], reqs[t][3]))


def _brute_resident(reqs, budget):
    """逐项重算：按优先级顺序贪心，放得下就驻留，否则跳过继续。"""
    resident, used = [], 0
    for tex in _brute_order(reqs):
        size = reqs[tex][0]
        if used + size <= budget + 1e-12:
            resident.append(tex)
            used += size
    return resident, used


def test_priority_order_matches_brute_force():
    stream = texturestream.TextureStream(10.0)
    reqs = {}
    for i, (tex, prio, distance) in enumerate([
            ("a", 1, 9.0), ("b", 3, 4.0), ("c", 3, 1.0), ("d", 2, 2.0),
            ("e", 0, 0.0), ("a", 3, 1.0), ("f", 1, 9.0)]):
        stream.request(tex, 1, prio, distance)
        reqs[tex] = (1, prio, distance, i)
        assert stream.queue() == _brute_order(reqs)


def test_same_priority_stable_by_submission_order():
    stream = texturestream.TextureStream(1000)
    for tex in ("a", "b", "c", "d"):
        stream.request(tex, 10, 5, 2)
    assert stream.resident() == ["a", "b", "c", "d"]


def test_resident_never_exceeds_budget_and_equals_brute():
    stream = texturestream.TextureStream(9)
    reqs = {}
    for i, (tex, size, prio) in enumerate([
            ("a", 5, 3), ("b", 4, 2), ("c", 6, 1), ("d", 2, 0)]):
        stream.request(tex, size, prio)
        reqs[tex] = (size, prio, 0, i)
        expected, used = _brute_resident(reqs, 9)
        assert stream.resident() == expected
        assert stream.bytes_used() == used
        assert stream.bytes_used() <= 9 + 1e-12


def test_resize_matches_brute_force_with_new_budget():
    stream = texturestream.TextureStream(3)
    reqs = {}
    for i, (tex, size, prio) in enumerate([
            ("a", 2, 3), ("b", 2, 2), ("c", 1, 1), ("d", 1, 0)]):
        stream.request(tex, size, prio)
        reqs[tex] = (size, prio, 0, i)
    for budget in (2, 4, 6, 100):
        stream.resize(budget)
        expected, used = _brute_resident(reqs, budget)
        assert stream.resident() == expected
        assert stream.bytes_used() == used
        assert stream.bytes_used() <= budget + 1e-12


def test_errors_are_distinguishable():
    with pytest.raises(texturestream.InvalidBudgetError):
        texturestream.TextureStream(0)
    with pytest.raises(texturestream.InvalidSizeError):
        texturestream.TextureStream(100).request("a", 0, 1)
    assert texturestream.InvalidBudgetError is not texturestream.InvalidSizeError


def test_ten_thousand_requests_under_budget():
    stream = texturestream.TextureStream(1000)
    start = time.perf_counter()
    for i in range(10000):
        stream.request("t%d" % (i % 4000), 1, i % 10, i % 7)
    elapsed = time.perf_counter() - start
    assert elapsed < 0.6
