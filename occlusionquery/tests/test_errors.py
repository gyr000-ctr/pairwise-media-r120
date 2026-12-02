"""非法输入的可区分报错。"""

import pytest

import occlusionquery as oq
from occlusionquery import (
    OcclusionQuery,
    InvalidBoxError,
    InvalidDelayError,
    InvalidFrameError,
    OutOfOrderReadError,
    ResultNotReadyError,
)


BOX = (0.0, 0.0, 1.0, 1.0)


def test_invalid_delay_values():
    for bad in (0, -1, -10):
        with pytest.raises(InvalidDelayError):
            OcclusionQuery(bad)
    for bad in (1.5, "2", None, True):
        with pytest.raises(InvalidDelayError):
            OcclusionQuery(bad)


def test_invalid_frame_values():
    q = OcclusionQuery(2)
    for bad in (-1, -100):
        with pytest.raises(InvalidFrameError):
            q.issue(bad, BOX)
    for bad in (1.0, "0", None, True):
        with pytest.raises(InvalidFrameError):
            q.issue(bad, BOX)


def test_invalid_box_shapes():
    q = OcclusionQuery(2)
    for bad in (
        (0, 0, 1),            # 元素数量不对
        (0, 0, 1, 1, 1),      # 元素数量不对
        (),
        [0, 0, 1],
        None,
        1234,
        "(0,0,1,1)",
    ):
        with pytest.raises(InvalidBoxError):
            q.issue(0, bad)


def test_invalid_box_coordinates():
    q = OcclusionQuery(2, width=10, height=10)
    for bad in (
        (1, 0, 0, 1),         # x1 < x0
        (0, 2, 1, 1),         # y1 < y0
        (-0.1, 0, 1, 1),      # 越界
        (0, 0, 11, 1),        # 越界
        (0, 0, 1, float("inf")),
        (float("nan"), 0, 1, 1),
        ("0", 0, 1, 1),       # 非数值
        (0, None, 1, 1),
    ):
        with pytest.raises(InvalidBoxError):
            q.issue(0, bad)


def test_error_categories_are_distinguishable():
    # 四类问题必须能区分，同时保留对内置基类的继承关系
    assert issubclass(InvalidDelayError, ValueError)
    assert issubclass(InvalidFrameError, ValueError)
    assert issubclass(InvalidBoxError, ValueError)
    assert issubclass(OutOfOrderReadError, RuntimeError)
    assert issubclass(ResultNotReadyError, RuntimeError)

    # 非法延迟与非法包围盒落到不同异常类型上
    with pytest.raises(Exception) as ei:
        OcclusionQuery(0)
    with pytest.raises(Exception) as eb:
        OcclusionQuery(2).issue(0, (1, 2, 3))
    assert ei.type is not eb.type
    assert isinstance(ei.value, InvalidDelayError)
    assert isinstance(eb.value, InvalidBoxError)
    assert not isinstance(ei.value, InvalidBoxError)
    assert not isinstance(eb.value, InvalidDelayError)


def test_degenerate_box_is_valid_and_empty():
    q = OcclusionQuery(1)
    i = q.issue(0, (2.0, 2.0, 2.0, 5.0))  # 零面积是合法盒子
    assert q.result(1, i) == 0


def test_bad_screen_dimensions():
    with pytest.raises(InvalidDelayError):
        OcclusionQuery(1, width=0)
    with pytest.raises(InvalidDelayError):
        OcclusionQuery(1, height=-3)
