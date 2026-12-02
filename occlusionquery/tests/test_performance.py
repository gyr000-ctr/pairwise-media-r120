"""性能（1 万次查询 ≤ 500 ms）与杂项契约。"""

import random
import time

import occlusionquery as oq
from occlusionquery import OcclusionQuery


def test_ten_thousand_queries_under_500ms():
    rng = random.Random(2026)
    width = height = 1024
    q = OcclusionQuery(2, width=width, height=height)

    n = 10_000
    frames = 100
    per_frame = n // frames
    issued = []
    t0 = time.perf_counter()
    for f in range(frames):
        for _ in range(per_frame):
            x0 = rng.randrange(0, width - 8)
            y0 = rng.randrange(0, height - 8)
            s = rng.randrange(2, 10)
            qid = q.issue(f, (x0, y0, x0 + s, y0 + s))
            issued.append((f, qid))
    issue_elapsed = time.perf_counter() - t0

    t0 = time.perf_counter()
    for f, qid in issued:
        v = q.result(f + 2, qid)
        assert isinstance(v, int) and v >= 0
    total_elapsed = issue_elapsed + (time.perf_counter() - t0)
    assert total_elapsed < 0.5, "1 万次查询耗时 %.3f s，超过 500 ms" % total_elapsed


def test_ten_thousand_disjoint_boxes():
    """最坏几何（无早退、每盒都要做并集统计）也要达标。"""
    n = 10_000
    q = OcclusionQuery(1, width=n * 2, height=n * 2)
    t0 = time.perf_counter()
    ids = [q.issue(0, (2 * i, 2 * i, 2 * i + 2, 2 * i + 2)) for i in range(n)]
    for qid in ids:
        assert q.result(1, qid) == 4  # 互不相交，全部完全可见
    assert time.perf_counter() - t0 < 0.5


def test_return_types():
    q = OcclusionQuery(2)
    qid = q.issue(0, (0.0, 0.0, 1.0, 1.0))
    assert isinstance(qid, int)
    assert isinstance(q.result(2, qid), int)
    assert isinstance(q.delay(), int)
    assert isinstance(q.pending(), int)
    assert isinstance(q.ready(2), bool)


def test_determinism_across_instances():
    boxes = [(0, 0, 8, 8), (1, 1, 7, 7), (6, 6, 10, 10),
             (3, 3, 4, 4), (7, 7, 12, 12)]
    values = []
    for _ in range(3):
        q = OcclusionQuery(2)
        ids = [q.issue(0, b) for b in boxes]
        values.append([q.result(2, i) for i in ids])
    assert values[0] == values[1] == values[2]


def test_issue_does_not_mutate_input_box():
    q = OcclusionQuery(1)
    box = [0.0, 0.0, 1.0, 1.0]
    snapshot = tuple(box)
    q.issue(0, box)
    assert tuple(box) == snapshot
    box = (0, 0, 1, 1)
    q.issue(0, box)
    assert box == (0, 0, 1, 1)


def test_only_standard_library_used():
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "occlusionquery"
    for py in root.glob("*.py"):
        text = py.read_text(encoding="utf-8")
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("from ."):
                continue  # 包内相对导入
            if stripped.startswith(("import ", "from ")):
                top = stripped.split()[1].split(".")[0]
                assert top in sys.stdlib_module_names, (
                    "发现非标准库依赖 %r（%s）" % (top, py.name))
