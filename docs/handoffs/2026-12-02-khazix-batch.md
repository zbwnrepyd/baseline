# 卡兹克信源批量验收交接

2026-12-02 的验收库为 `data/khazix-2026-12-02.sqlite3`。API 使用 18005 端口，Web 使用 15179 端口，重启命令见 [README](../../README.md#卡兹克信源批量验收库)。

## 采集范围

从鳄鱼信息台现有 PostgreSQL 库只读提取 1,069 条采集记录的统计。99 个信源的 859 条带标题和正文的记录进入文档导入。按正文哈希去重后有 857 篇文档，原始正文、标题、URL 和已有发布日期逐条核对。其余 161 条只有摘要，49 条没有正文或摘要。入库记录中有 105 条的正文字段与摘要字段相同，部分采集内容是节目简介或摘要。

## 保存结果

| 项目 | 计数 |
| --- | ---: |
| 已完成 live 抽取 | 5 篇 |
| 本轮抽取失败 | 104 篇 |
| 待处理 | 748 篇 |
| 当前 Claim | 924 条 |
| 有逐字引句和坐标的 Claim | 920 条 |
| 引句缺少坐标，已列为待复核 | 4 条 |
| 有效 Case | 128 个 |
| 已完成发现轮 | 0 轮 |
| 已保存 Pattern / active Baseline | 0 / 0 |

924 条 Claim 中，570 条来自已完成文档，354 条来自部分分段成功的文档。部分采集正文是单行长段落，抽取引用整段时会保留较大的引句窗口，阅读时应定位到支持该陈述的句子。

HTTP 和本地 stdio MCP 返回了相同的 Case、Claim、原文链接和逐字引句。MKT1 在自有通讯中说明其 MCP 分享本机构报告数据。据此通过 `POST /api/feedback` 保存了一条来源确认。反馈已进入日志，对应 Case ID 和行动 Claim ID 保持稳定，来源组已更新。完整重抽与发现后的反馈重放仍待 live 服务恢复。[查看该条原文证据](http://127.0.0.1:15179/?view=documents&document=b4faac76-d206-4d6f-b2a7-c34898147125&document_claim=e4cfd1e1-3c50-4ab4-b2de-fdd600e4fbc5)

## 阻塞与续跑

首轮出现连续 HTTP 429。暂停后，单请求探测一度恢复到 HTTP 200。恢复批处理和验收库副本的发现复核均收到 HTTP 402，最小请求确认上游返回 `Insufficient Balance`。发现已经进入 live 复核，事务未提交。已停止批处理，SQLite 完整性和外键检查通过。

模型服务恢复后，在仓库根目录运行以下命令。批处理读取保存的采集映射，跳过已处理文档，失败及待处理文档保留现有 ID，单篇的抽取保存、反馈重放和 Case 组装由现有服务执行。后端从 `.env` 读取模型配置。

```bash
uv run --no-sync --env-file .env python data/samples/khazix-2026-12-02/batch.py --retry
BASELINE_DB_PATH=data/khazix-2026-12-02.sqlite3 uv run --env-file .env --extra discovery baseline discover --mode live
```

## 交接

- 主 Agent 使用当前工作区，业务代码沿用现有实现，交接文件未提交。
- 改动的交接文件为 `README.md` 和本页。SQLite 库、采集映射和本机续跑文件由 Git 忽略。
- 测试为后端 218 项及前端 78 项通过，Ruff 与前端构建通过。
- 复用原文导入、live 抽取、反馈、发现和 HTTP/MCP 查询接口。待完成 852 篇抽取、一次全库发现，以及发现后的反馈重跑与模式取证。
