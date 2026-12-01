# texturestream

## 题面（可直接粘贴）

纹理流送（优先级队列 + 驻留预算）。约束：必须按（LOD 需求度, 距离）构造优先级队列并做惰性更新，出队顺序与暴力全排序逐项一致（≤1e-12）；驻留字节数不超过预算（≤1e-12）且淘汰后剩余等于逐项重算；同优先级必须按提交序稳定；预算变更后驻留集合等于按新预算重新淘汰的暴力结果（集合差为 0）；1 万次请求不超过 600 ms；非法预算与非法纹理大小可区分报错。 工作目录为仓库内的 texturestream/。 验收：cd texturestream && python -m pytest tests -q。 实现只允许使用 Python 标准库。

## 运行方式

```bash
cd texturestream && python -m pytest tests -q
```

初始 15 failed（实现前）。仅使用 Python 标准库。

## 字段

- 所属领域：游戏、图形与多媒体
- 子方向：图形渲染
- 任务类型：Bugfix
- 语言/框架：Python 3, pytest
- 环境可复现等级：无外部依赖
