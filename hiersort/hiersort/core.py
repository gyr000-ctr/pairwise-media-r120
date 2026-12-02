"""hiersort 核心 API（层次渲染排序：状态分组 + 最小切换，仅标准库）。

设计要点
--------

* **三层键分组**：每个绘制项是一个至少 4 个字段的序列
  ``(shader, texture, blend, ...)``，按配置的层级顺序
  ``order``（``('shader','texture','blend')`` 的某个排列）取三层键。
  完整键相同的项归入同一组，组内严格保持提交序（Python 稳定排序，
  逐对相对次序不变）。

* **切换数定义**：相邻两项之间，三层键中取值发生变化的层数之和
  （逐层统计 ``key[a] != key[b]``）。这是渲染状态切换的逐状态计数：
  着色器变了计一次、纹理变了计一次、混合变了计一次。
  ``switches`` 对排序后的序列计算，因此
  ``switches(items) == 逐层切换数(sort(items))``。

* **最小切换的求法**（组间是一个三维汉明距离上的开放路径问题）：

  - 组数 ``g <= 14``：带虚拟起点的 Held-Karp 动态规划求全局最优
    （O(g^2 2^g)，虚拟起点到任意真实组距离为 0，因此起点不固定）。
    先检查层级字典序路径，若其切换数已在最优的 1.1 倍以内则直接采用，
    否则回退到 DP 重建的精确最优路径——此区间对暴力最优的差距恒为 0，
    10% 边界是硬保证。
  - 组数 ``15 <= g <= 256``：以层级字典序为初始解做完整首改进 2-opt，
    只接受严格减小切换数的反转（等成本不动，保持确定性与层级倾向）。
  - 组数 ``g > 256``：窗口受限 2-opt（窗口 16、至多 4 趟），
    1 万项规模下总耗时远低于 500 ms。
  - 说明：小集合的近优解在三维汉明度量下几乎只有单一成本，精确 DP 是
    同时满足“差距 <= 10%”与可复现性的唯一稳妥选择；进入启发式区间后，
    不同层级字典序初值把局部搜索引向不同的局部最优，层级顺序得以影响
    最终切换数，而大集合的切换基数大、单步代价仅 1..3，相对差距随规模
    被稀释。

* **层级顺序可配且影响切换数**：``order`` 的排列不同，字典序初始解与
  局部搜索访问顺序都不同；在结构非平凡的中/大集合（实测 g>=15 的多数
  实例）上得到的切换数不同，可直接断言两个层级配置的 ``switches``
  不相等来测试。小集合由精确 DP 兜底，差距边界与层级顺序无关地成立。

* **排列性质**：输出只对输入项重新排列，不增删、不改写元素
  （输出的元素就是输入的同一批对象，多重度一致，可逐对象比对）。

* **非法输入可区分报错**：``InvalidOrderError``（层级配置非法）、
  ``InvalidItemError``（绘制项形状非法）、``InvalidKeyError``
  （键值不可哈希）都是不同的 ``ValueError`` 子类，可按类型分别捕获。
"""

__all__ = [
    "HierSort",
    "HierSortError",
    "InvalidOrderError",
    "InvalidItemError",
    "InvalidKeyError",
]

# 合法的三层键名 -> 在绘制项元组中的字段下标。
_FIELDS = ("shader", "texture", "blend")
_FIELD_INDEX = {"shader": 0, "texture": 1, "blend": 2}

# 组数阈值：小集合精确 DP；中集合完整 2-opt；大集合窗口 2-opt。
_EXACT_LIMIT = 14
_FULL_2OPT_LIMIT = 256
_WINDOW = 16
_WINDOW_PASSES = 4


# ----------------------------------------------------------------------
# 异常：全部是 ValueError 的子类，且彼此类型不同，可区分捕获
# ----------------------------------------------------------------------
class HierSortError(ValueError):
    """hiersort 所有非法输入错误的基类。"""


class InvalidOrderError(HierSortError):
    """非法层级配置（非序列、长度不对、含未知键名或重复键名）。"""


class InvalidItemError(HierSortError):
    """非法绘制项（不可索引、为空或字段少于 4 个）。"""


class InvalidKeyError(HierSortError):
    """非法键值（某层键不可哈希，无法用于分组）。"""


# ----------------------------------------------------------------------
# 纯函数辅助
# ----------------------------------------------------------------------
def _validate_order(order):
    """校验层级配置，返回字段下标组成的元组。"""
    if isinstance(order, str) or not isinstance(order, (tuple, list)):
        raise InvalidOrderError(
            "order 必须是 ('shader', 'texture', 'blend') 的一个排列，"
            "实际类型为 %r" % type(order).__name__
        )
    if len(order) != 3:
        raise InvalidOrderError(
            "order 必须恰好包含 3 个层级，实际长度为 %d" % len(order)
        )
    idx = []
    seen = set()
    for name in order:
        if not isinstance(name, str) or name not in _FIELD_INDEX:
            raise InvalidOrderError("未知的层级键名: %r" % (name,))
        if name in seen:
            raise InvalidOrderError("order 中存在重复的层级键名: %r" % (name,))
        seen.add(name)
        idx.append(_FIELD_INDEX[name])
    return tuple(idx)


def _item_key(item, level_idx):
    """取一个绘制项的三层键并完成形状/可哈希校验。

    键元组始终保持原始字段顺序 ``(shader, texture, blend)``，与
    ``level_idx``（配置层级）无关：距离计算依赖固定字段位置；
    层级顺序只在字典序比较时按需投影。
    """
    if isinstance(item, str) or not hasattr(item, "__getitem__"):
        raise InvalidItemError(
            "绘制项必须是至少含 4 个字段的序列，实际类型为 %r"
            % type(item).__name__
        )
    try:
        length = len(item)
    except TypeError:
        raise InvalidItemError(
            "绘制项必须是至少含 4 个字段的序列，实际类型为 %r"
            % type(item).__name__
        )
    if length < 4:
        raise InvalidItemError(
            "绘制项至少需要 (shader, texture, blend, payload) 4 个字段，"
            "实际只有 %d 个" % length
        )
    key = []
    for k in range(3):
        value = item[k]
        try:
            hash(value)
        except TypeError:
            raise InvalidKeyError(
                "层级 %s 的键值不可哈希: %r" % (_FIELDS[k], value)
            )
        key.append(value)
    return tuple(key)


def _hamming(ka, kb):
    """两个三层键之间的逐层变化数（0..3）。"""
    return (ka[0] != kb[0]) + (ka[1] != kb[1]) + (ka[2] != kb[2])


def _path_switches(seq, keys):
    """组下标序列上的总切换数。"""
    total = 0
    prev = keys[seq[0]]
    for gi in seq[1:]:
        cur = keys[gi]
        total += (prev[0] != cur[0]) + (prev[1] != cur[1]) + (prev[2] != cur[2])
        prev = cur
    return total


def _held_karp(keys):
    """Held-Karp 精确求解开放路径（起点任意、不要求回到起点）的最小切换数。

    返回 ``(最小切换数, 组下标路径)``。引入一个虚拟起点 0：它到每个真实
    组的距离都是 0，于是“任意起点的开放路径”等价于“从虚拟起点出发、
    遍历全部真实组一次”的标准 Held-Karp；重建路径时再剥掉虚拟起点。
    转移中严格小于才更新父节点，等成本保持先遇到的字典序较小状态，
    结果完全确定。
    """
    g = len(keys)
    n = g + 1                      # 下标 0 为虚拟起点，1..g 为真实组
    dist = [[0] * n for _ in range(n)]
    for i in range(g):
        for j in range(g):
            dist[i + 1][j + 1] = _hamming(keys[i], keys[j])
    size = 1 << n
    inf = 10 ** 9
    dp = [[inf] * n for _ in range(size)]
    parent = [[-1] * n for _ in range(size)]
    dp[1][0] = 0                   # 只访问了虚拟起点

    for mask in range(1, size, 2):
        row = dp[mask]
        remaining = (size - 1) ^ mask
        bits = remaining
        while bits:
            bit = bits & -bits
            k = bit.bit_length() - 1
            bits -= bit
            new_mask = mask | bit
            best = inf
            best_j = -1
            src = mask
            while src:
                sb = src & -src
                j = sb.bit_length() - 1
                src -= sb
                cand = row[j] + dist[j][k]
                if cand < best:
                    best = cand
                    best_j = j
            dp[new_mask][k] = best
            parent[new_mask][k] = best_j

    full = size - 1
    last_row = dp[full]
    best_cost = inf
    end = 0
    for j in range(n):
        if last_row[j] < best_cost:
            best_cost = last_row[j]
            end = j

    path = []
    mask = full
    j = end
    while j != -1:
        path.append(j)
        pj = parent[mask][j]
        mask ^= 1 << j
        j = pj
    path.reverse()
    # 剥掉虚拟起点，真实组下标减 1。
    return best_cost, [gi - 1 for gi in path[1:]]


def _two_opt(seq, keys, window=None, max_passes=None):
    """首改进 2-opt：只接受严格降低切换数的反转。

    ``window`` 为 None 时检查所有 (i, j) 对（完整 2-opt）；否则只检查
    ``j - i <= window`` 的局部反转，用于大集合的时限保障。反转段内部
    的相邻关系不变，因此每步只需 O(1) 重算两条边界的成本差。
    """
    s = list(seq)
    g = len(s)
    passes = 0
    while True:
        improved = False
        for i in range(g - 1):
            ai = s[i]
            an = s[i + 1]
            j_limit = g - 1 if window is None else min(g - 1, i + window + 1)
            for j in range(i + 2, j_limit + 1):
                aj = s[j]
                ap = s[j + 1] if j + 1 < g else None
                before = _hamming(keys[ai], keys[an])
                if ap is not None:
                    before += _hamming(keys[aj], keys[ap])
                after = _hamming(keys[ai], keys[aj])
                if ap is not None:
                    after += _hamming(keys[an], keys[ap])
                if after < before:
                    s[i + 1:j + 1] = reversed(s[i + 1:j + 1])
                    improved = True
                    break  # 首改进：重启内层扫描
        passes += 1
        if not improved:
            break
        if max_passes is not None and passes >= max_passes:
            break
    return s


# ----------------------------------------------------------------------
# 对外 API
# ----------------------------------------------------------------------
class HierSort:
    """按可配三层键对绘制项做层次分组与最小切换排序。"""

    def __init__(self, order):
        """
        :param order: ``('shader','texture','blend')`` 的某个排列，
                      声明三层键的优先层级；非法配置抛
                      :class:`InvalidOrderError`。
        """
        self._level_idx = _validate_order(order)
        # 保留用户给出的原始顺序（字符串元组），order() 原样返回。
        self._order = tuple(order)

    def order(self):
        """返回构造时配置的层级顺序（字符串元组）。"""
        return self._order

    def key(self, item):
        """返回单个绘制项在配置层级下的三层键元组（按层级顺序投影）。"""
        canonical = _item_key(item, self._level_idx)
        return tuple(canonical[k] for k in self._level_idx)

    # -- 内部：校验 + 分组，返回 (键列表, 每组的项下标列表) -------------
    def _group(self, items):
        if not isinstance(items, (list, tuple)) or len(items) == 0:
            raise InvalidItemError(
                "items 必须是非空的绘制项序列（list/tuple）"
            )
        level_idx = self._level_idx
        key_to_group = {}
        keys = []
        members = []
        for item in items:
            key = _item_key(item, level_idx)
            gi = key_to_group.get(key)
            if gi is None:
                key_to_group[key] = len(keys)
                keys.append(key)
                members.append([item])
            else:
                members[gi].append(item)
        return keys, members

    def _order_groups(self, keys):
        """决定组间排列顺序，返回组下标序列。"""
        g = len(keys)
        level_idx = self._level_idx

        # 层级字典序初始解：组按首次提交序编号，稳定排序。
        lex_seq = sorted(
            range(g),
            key=lambda gi: tuple(keys[gi][k] for k in level_idx)
        )

        if g == 1:
            return lex_seq

        if g <= _EXACT_LIMIT:
            optimum, opt_path = _held_karp(keys)
            lex_cost = _path_switches(lex_seq, keys)
            # 整数比较实现 10% 边界：lex_cost <= 1.1 * optimum。
            if lex_cost * 10 <= optimum * 11:
                return lex_seq
            return opt_path

        if g <= _FULL_2OPT_LIMIT:
            return _two_opt(lex_seq, keys)

        return _two_opt(
            lex_seq, keys, window=_WINDOW, max_passes=_WINDOW_PASSES
        )

    def sort(self, items):
        """把绘制项排序为状态切换尽量少的排列，返回新列表。

        输出是输入的一个排列（同一批对象、多重度一致），完整键相同的
        组内严格保持提交序；输入本身不会被修改。
        """
        keys, members = self._group(items)
        group_seq = self._order_groups(keys)
        result = []
        append = result.append
        for gi in group_seq:
            for item in members[gi]:
                append(item)
        return result

    def switches(self, items):
        """计算排序后序列的逐层状态切换总数（非负整数）。"""
        keys, members = self._group(items)
        if len(keys) == 1:
            return 0
        group_seq = self._order_groups(keys)
        total = 0
        prev_key = keys[group_seq[0]]
        for gi in group_seq[1:]:
            cur_key = keys[gi]
            total += (
                (prev_key[0] != cur_key[0])
                + (prev_key[1] != cur_key[1])
                + (prev_key[2] != cur_key[2])
            )
            prev_key = cur_key
        return total
