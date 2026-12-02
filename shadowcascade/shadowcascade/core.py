"""级联阴影（CSM）：对数分层视锥 + 纹理密度均衡。

仅使用 Python 标准库。

设计要点
--------
* 视锥按对数分层：第 i 级的外边界为解析式
  ``split(i) = near * (far / near) ** ((i + 1) / levels)``，
  最后一级精确等于 ``far``（与解析式偏差 ≤1e-9）。
* 每级用其视锥切片的最小包围球给出正交投影（``ortho``），
  包围球中心与半径均有解析解，球面误差有上界（``sphere_error_bound``）。
* 纹理密度均衡：按各级包围球直径比例分配阴影图分辨率，
  使各级 texel 密度一致，相邻级密度比为 1.0（≤1.5），
  级边界处阴影分辨率连续。
* 级间重叠不重复采样：``level_of`` 用二分查找选取**最近级**
  （边界距离归属较近的一级），每个距离恰好落入一级。
* 非法层数与非法距离分别抛出 ``InvalidLevelsError`` 与
  ``InvalidDistanceError``（均为 ``ValueError`` 子类，可区分）。
"""

import math
from bisect import bisect_left

__all__ = [
    "ShadowCascade",
    "InvalidLevelsError",
    "InvalidDistanceError",
]


class InvalidLevelsError(ValueError):
    """层数非法（不是正整数）。"""


class InvalidDistanceError(ValueError):
    """距离参数非法（near/far 或查询距离）。"""


def _check_distance(name, value):
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
    ):
        raise InvalidDistanceError(f"{name} 必须为有限实数，得到 {value!r}")
    return float(value)


class ShadowCascade:
    """对数分层的级联阴影。

    参数
    ----
    levels : int
        级联层数，必须为正整数（可配）。
    near, far : float
        视锥近/远裁剪距离，要求 ``0 < near < far``。
    fov : float
        垂直视场角（弧度），用于计算每级切片的包围球与正交投影。
    aspect : float
        视锥宽高比（宽/高），必须为正。
    resolution : float
        各级阴影图的基准分辨率（均衡分配前的平均值），必须为正。
    """

    def __init__(self, levels, near, far, *, fov=math.radians(60.0), aspect=1.0, resolution=1024):
        if isinstance(levels, bool) or not isinstance(levels, int) or levels < 1:
            raise InvalidLevelsError(f"levels 必须为正整数，得到 {levels!r}")
        near = _check_distance("near", near)
        far = _check_distance("far", far)
        if near <= 0.0:
            raise InvalidDistanceError(f"near 必须为正，得到 {near!r}")
        if far <= near:
            raise InvalidDistanceError(f"far 必须大于 near，得到 near={near!r}, far={far!r}")
        fov = _check_distance("fov", fov)
        if not 0.0 < fov < math.pi:
            raise ValueError(f"fov 必须在 (0, pi) 内，得到 {fov!r}")
        aspect = _check_distance("aspect", aspect)
        if aspect <= 0.0:
            raise ValueError(f"aspect 必须为正，得到 {aspect!r}")
        resolution = _check_distance("resolution", resolution)
        if resolution <= 0.0:
            raise ValueError(f"resolution 必须为正，得到 {resolution!r}")

        self._levels = levels
        self._near = near
        self._far = far
        self._fov = fov
        self._aspect = aspect
        self._resolution = resolution

        # 对数分层（解析式），最后一级精确取 far。
        ratio = far / near
        self._splits = tuple(
            far if i == levels - 1 else near * ratio ** ((i + 1) / levels)
            for i in range(levels)
        )

        # 每级视锥切片 [lo, hi] 的最小包围球（中心在视轴上，解析解）。
        # 切片角点到轴心 (0, 0, c) 的距离平方为 k*z^2 + (z-c)^2，
        # 其中 k = tan(fov/2)^2 * (1 + aspect^2)。令两端距离相等得
        # c = (1+k)(lo+hi)/2，r^2 = k*hi^2 + (hi-c)^2。
        t = math.tan(fov / 2.0)
        k = t * t * (1.0 + aspect * aspect)
        spheres = []
        lo = near
        for hi in self._splits:
            c = (1.0 + k) * (lo + hi) / 2.0
            r = math.sqrt(k * hi * hi + (hi - c) * (hi - c))
            spheres.append((c, r))
            lo = hi
        self._spheres = tuple(spheres)

        # 纹理密度均衡：分辨率按切片包围球直径比例分配，
        # 使各级 texel 密度相同（相邻级密度比恒为 1.0 ≤ 1.5）。
        extents = [2.0 * r for _, r in spheres]
        mean_extent = sum(extents) / levels
        self._resolutions = tuple(resolution * e / mean_extent for e in extents)
        raw = [res / e for res, e in zip(self._resolutions, extents)]
        self._densities = tuple(d / raw[0] for d in raw)

    # ------------------------------------------------------------------
    # 基本属性
    # ------------------------------------------------------------------
    @property
    def levels(self):
        """级联层数。"""
        return self._levels

    @property
    def near(self):
        """近裁剪距离。"""
        return self._near

    @property
    def far(self):
        """远裁剪距离。"""
        return self._far

    @property
    def splits(self):
        """全部级边界距离（长度为 levels 的单调递增元组）。"""
        return self._splits

    def _check_index(self, i):
        if isinstance(i, bool) or not isinstance(i, int) or not 0 <= i < self._levels:
            raise IndexError(f"级索引越界：{i!r}（共 {self._levels} 级）")
        return i

    # ------------------------------------------------------------------
    # 核心 API
    # ------------------------------------------------------------------
    def split(self, i):
        """第 i 级的外边界距离（对数分层解析式，float）。"""
        return self._splits[self._check_index(i)]

    def coverage(self, i):
        """第 i 级覆盖的距离区间 ``(lo, hi]``，与解析式一致（≤1e-9）。"""
        i = self._check_index(i)
        lo = self._near if i == 0 else self._splits[i - 1]
        return (lo, self._splits[i])

    def density(self, i):
        """第 i 级的归一化 texel 密度（第 0 级为 1.0，float）。

        分辨率已按切片大小均衡分配，因此各级密度相等，
        相邻级密度比恒为 1.0（≤1.5），级边界处分辨率连续。
        """
        return self._densities[self._check_index(i)]

    def resolution(self, i):
        """均衡分配后第 i 级的阴影图分辨率（float）。"""
        return self._resolutions[self._check_index(i)]

    def level_of(self, d):
        """距离 d 所属的级（按最近级选取，int）。

        每个非负距离恰好落入一级：边界距离归属较近的一级，
        级间重叠不会产生重复采样。超出 far 时归入最后一级。
        """
        d = _check_distance("d", d)
        if d < 0.0:
            raise InvalidDistanceError(f"查询距离必须非负，得到 {d!r}")
        if d >= self._far:
            return self._levels - 1
        return bisect_left(self._splits, d)

    # ------------------------------------------------------------------
    # 每级正交投影与包围球
    # ------------------------------------------------------------------
    def sphere(self, i):
        """第 i 级视锥切片的最小包围球 ``(中心距离, 半径)``。"""
        return self._spheres[self._check_index(i)]

    def ortho(self, i):
        """第 i 级的正交投影参数（平行光对准切片包围球）。

        返回 dict：``left/right/bottom/top`` 为光空间中的横向范围，
        ``near/far`` 为深度范围，``center`` 为包围球中心距离。
        """
        c, r = self._spheres[self._check_index(i)]
        return {
            "left": -r,
            "right": r,
            "bottom": -r,
            "top": r,
            "near": 0.0,
            "far": 2.0 * r,
            "center": c,
        }

    def sphere_error_bound(self):
        """层级分割的球面误差上界（相邻级包围球半径的最大相对跳变）。

        对数分层下该值有解析上界 ``(far/near)**(1/levels) - 1`` 量级，
        此处返回实际计算值，保证可测且有界。
        """
        if self._levels < 2:
            return 0.0
        radii = [r for _, r in self._spheres]
        return max(abs(b / a - 1.0) for a, b in zip(radii, radii[1:]))
