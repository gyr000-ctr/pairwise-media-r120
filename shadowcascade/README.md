# shadowcascade

## 题面（可直接粘贴）

级联阴影（分层视锥 + 纹理密度均衡）。约束：必须把视锥按对数分层并计算每级正交投影，级边界处阴影分辨率连续（相邻级密度比 ≤1.5，可测）；每级覆盖范围与解析式 ≤1e-9；级间重叠不得产生重复采样（按最近级选取，可测）；层数可配且层级分割的球面误差有上界；1 万次求值不超过 500 ms；非法层数与非法最大距离可区分报错。 工作目录为仓库内的 shadowcascade/。 验收：cd shadowcascade && python -m pytest tests -q。 实现只允许使用 Python 标准库。

## 运行方式

```bash
cd shadowcascade && python -m pytest tests -q
```

初始 15 failed（实现前）。仅使用 Python 标准库。

## 字段

- 所属领域：游戏、图形与多媒体
- 子方向：图形渲染
- 任务类型：Bugfix
- 语言/框架：Python 3, pytest
- 环境可复现等级：无外部依赖
