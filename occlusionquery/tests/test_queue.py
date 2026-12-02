"""延迟帧结果与按帧号排队的队列语义。"""

import pytest

import occlusionquery as oq
from occlusionquery import (
    OcclusionQuery,
    OutOfOrderReadError,
    ResultNotReadyError,
    InvalidFrameError,
)


BOX = (0.0, 0.0, 1.0, 1.0)


def test_result_not_readable_before_delay():
    q = OcclusionQuery(2)
    i = q.issue(0, BOX)
    assert q.ready(1) is False
    with pytest.raises(ResultNotReadyError):
        q.result(1, i)
    assert q.ready(2) is True
    assert isinstance(q.result(2, i), int)


def test_delay_one_boundary():
    q = OcclusionQuery(1)
    i = q.issue(0, BOX)
    with pytest.raises(ResultNotReadyError):
        q.result(0, i)
    assert q.result(1, i) == 1  # 1x1 像素盒，无遮挡


def test_reading_frame_must_be_monotonic():
    q = OcclusionQuery(1)
    q.issue(0, BOX)
    q.result(1, 0)
    with pytest.raises(OutOfOrderReadError):
        q.result(0, 0)  # 帧号回退 = 乱序读取


def test_ready_frame_must_be_monotonic():
    q = OcclusionQuery(1)
    q.issue(0, BOX)
    q.ready(2)
    with pytest.raises(OutOfOrderReadError):
        q.ready(1)


def test_issue_frame_must_be_monotonic():
    q = OcclusionQuery(1)
    q.issue(2, BOX)
    with pytest.raises(InvalidFrameError):
        q.issue(1, BOX)


def test_results_queue_by_frame_skipping_batch_errors():
    q = OcclusionQuery(2)
    a = q.issue(0, BOX)
    b = q.issue(3, BOX)
    # 帧 0 的批次还没读，直接读帧 3 的结果 => 乱序
    with pytest.raises(OutOfOrderReadError):
        q.result(5, b)
    assert q.result(5, a) == 1
    assert q.result(5, b) == 1


def test_same_frame_batch_fifo():
    q = OcclusionQuery(1)
    a = q.issue(0, (0, 0, 4, 4))
    b = q.issue(0, (1, 1, 3, 3))
    assert q.result(1, a) == 16
    assert q.result(1, b) == 0  # 被 a 完全覆盖
    with pytest.raises(OutOfOrderReadError):
        q.result(1, a)  # 每个结果只能出队一次


def test_empty_query_returns_zero():
    q = OcclusionQuery(2)
    assert q.result(2, 99) == 0
    assert q.result(2, 123456) == 0
    # 空查询不消费队列，真实查询仍可读（在帧 2 发起、帧 4 读取）
    i = q.issue(2, BOX)
    assert q.result(4, i) == 1


def test_pending_counts_unconsumed():
    q = OcclusionQuery(1)
    assert q.pending() == 0
    a = q.issue(0, BOX)
    b = q.issue(0, BOX)
    assert q.pending() == 2
    q.result(1, a)
    assert q.pending() == 1
    q.result(1, b)
    assert q.pending() == 0
    assert q.ready(1) is True  # 无待读时恒为可读


def test_multi_frame_delay_windows():
    q = OcclusionQuery(3)
    ids = [q.issue(f, (0, 0, 2, 2)) for f in range(5)]
    # 读取时钟推进到帧 2：头批次（帧 0）需要 0 + 3 = 3 才可读
    with pytest.raises(ResultNotReadyError):
        q.result(2, ids[0])
    for f, i in enumerate(ids):
        assert q.result(f + 3, i) == 4


def test_ready_reflects_queue_head_not_caller_choice():
    q = OcclusionQuery(2)
    q.issue(5, BOX)
    assert q.ready(6) is False
    assert q.ready(7) is True
