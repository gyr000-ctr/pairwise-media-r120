"""遮挡查询（分层包围盒近似 + 延迟帧结果），仅依赖 Python 标准库。"""

from .core import (
    InvalidBoxError,
    InvalidDelayError,
    InvalidFrameError,
    OcclusionQuery,
    OcclusionQueryError,
    OutOfOrderReadError,
    ResultNotReadyError,
)
from .bvh import (
    FrameOcclusion,
    build_bvh,
    rasterize,
    visible_pixels_brute,
    visible_pixels_bvh,
    visible_pixels_exact,
)

__all__ = [
    "OcclusionQuery",
    "OcclusionQueryError",
    "InvalidDelayError",
    "InvalidFrameError",
    "InvalidBoxError",
    "OutOfOrderReadError",
    "ResultNotReadyError",
    "FrameOcclusion",
    "build_bvh",
    "rasterize",
    "visible_pixels_bvh",
    "visible_pixels_exact",
    "visible_pixels_brute",
]
