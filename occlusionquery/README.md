# occlusionquery

## 题面（可直接粘贴）

遮挡查询（包围盒近似 + 延迟结果）。约束：必须用分层包围盒近似做遮挡判定并支持延迟帧结果（N 帧后才可读），近似判定与精确像素统计一致（≤1e-12）；保守策略下不得误判可见为遮挡（逐盒可测）；查询结果必须按帧号排队，乱序读取必须报错（可测）；空查询返回 0；1 万次查询不超过 500 ms；非法帧延迟与非法包围盒可区分报错。 工作目录为仓库内的 occlusionquery/。 验收：cd occlusionquery && python -m pytest tests -q。 实现只允许使用 Python 标准库。

## 运行方式

```bash
cd occlusionquery && python -m pytest tests -q
```

初始 15 failed（实现前）。仅使用 Python 标准库。

## 字段

- 所属领域：游戏、图形与多媒体
- 子方向：图形渲染
- 任务类型：Bugfix
- 语言/框架：Python 3, pytest
- 环境可复现等级：无外部依赖
