# Web 真实数据入口交接

Agent：主 Agent；实现基于 `codex/core-chain`，提交分支为 `codex/live-only-closeout`，合入目标为 `main`；提交与合并记录以 Git 历史为准。

## 用户要求与实现

用户明确不需要演示数据。Web 移除演示加载按钮和 Fixture/Live 选择，处理文档、发现模式均固定发送 `mode: live`；同步处理按钮、提示及文档。保留历史抽取模式标签，后端 Fixture 接口继续用于隔离自动化回归测试。

当前真实库 `data/core-chain.sqlite3` 保持 19 篇真实文档、0 篇演示资料，1 篇已处理、18 篇待处理；有效结果仍为 27 Claim、4 Case、4 个候选 Pattern。本轮没有重新抽取或发现。

## 改动文件

- `web/src/main.tsx`：移除演示入口、运行模式状态和 Fixture 禁用分支；固定真实模式请求。
- `README.md`：日常入口统一指向真实库，移除演示及旧混合测试库的启动说明。
- `web/README.md`：说明 Web 固定真实模式。
- `ARCHITECTURE.md`：记录 Web 使用真实模型、后端 Fixture 用于回归测试的边界。
- `docs/handoffs/2026-11-16-live-only-web.md`：本交接。

保留工作区已有的文档改动，未改动共享 DTO、后端服务或接口。只读子 Agent 核对了模式状态依赖和现有测试覆盖，无独立文件修改。

## 本地环境整理

- 已停止演示后端 18002 和演示 Web 15175；真实入口 <http://127.0.0.1:15174/?view=documents> 与后端 18001 继续运行。
- `data/core-chain-demo.sqlite3` 与旧混合库 `data/live-test.sqlite3`（包含 1 篇真实文章的旧结果、4 篇演示资料）及各自 WAL/SHM 文件完整移至 `/Users/calmfish/.local/share/baseline/retired-demo-2026-11-16/`。移动前后文件哈希一致，归档库 `PRAGMA quick_check` 均为 `ok`；需要历史结果时可恢复，不作为日常入口。
- 真实样本库、导入前备份 `data/core-chain-before-local-import-2026-11-16.sqlite3` 和 19 篇本地原文均保留。

## 如何运行

现役重启及批处理命令统一见[README](../../README.md)。真实模型配置缺失时仍明确报错。

## 验证

- `npm --prefix web test`：16 / 16 通过。
- `npm --prefix web run build`：TypeScript 检查和 Vite 构建通过。
- `uv run pytest -q tests/integration/test_api.py`：14 / 14 通过。
- 浏览器刷新实际页面：Document 19、Claim 27、Case 4、Pattern / Baseline 4；没有模式选择器或演示加载按钮。
- 真实 API 返回 19 篇，按 source_kind、extraction_mode 及既有演示标题标识检查，演示记录为 0；两个演示端口已关闭。
- 本轮修改文件的 `git diff --check` 通过。

实现接口：复用 `/api/process`、`/api/discover`，Web 固定选择 Live。契约改动请求：无。未新增测试框架或修改后端 Fixture 回归链路。

## 剩余状态

18 篇文档仍待真实抽取；当前没有新增真实模型调用或新的 Baseline 晋级验收。

## 2026-11-16 知识收尾核对

知识核对时位于 `main`，HEAD 为 `8fa2165`；当时保留的 Web 与文档改动尚未提交。用户随后授权提交并合入 `main`，本地集成采用 `codex/live-only-closeout` 提交后以 `--no-ff` 合并，实际结果可从 Git 历史核对。README 是现役入口、数据快照与剩余验收的唯一说明；历史计划和交接保留当轮证据并指回 README。

| 事实面 | 状态 | 证据与处理 |
|---|---|---|
| 代码 | `verified-current` | Web 固定 Live；HTTP、CLI、MCP 仍保留 Fixture 参数供隔离回归使用 |
| 运行态 | `verified-current` | 18001 与 15174 的五类读取接口均返回 200；页面显示 19 / 27 / 4 / 4，无演示入口；15175、18002 已关闭 |
| 文档 | `changed-and-verified` | 盘点 16 份项目 Markdown；对齐真实模型流程，历史计划与旧入口补状态提示，14 个本地链接全部有效 |
| 规则 | `changed-and-verified` | 当前读取链为全局与项目 AGENTS，无项目嵌套规则或同源软链；日常命令改为 Live，明确 Fixture 不得进入真实库；全局规则未修改 |
| 记忆 | `out-of-scope` | 本机存在 Codex 生成记忆，按 `generated-read-only` 处理，未读取内容或写入项目事实 |
| 工作区 | `verified-current` | 1 个工作树；所有未提交改动保留；11 个旧分支均已合入或补丁等价，仅完成盘点，未删除 |

本轮修改文件：`README.md`、`AGENTS.md`、`BASELINE_SPEC.md`、`CONTRACTS.md`、`HANDOFF.md`、`PARALLEL_PLAN.md`；两份 2026-11-15 计划、两份当日交接、本地导入交接与本交接。`CODEX_START_PROMPT.md` 和归档修订已有明确历史定位，未改。

验证：`uv run pytest -q` 为 106 / 106；`uv run ruff check .` 通过；Web 测试 16 / 16、构建通过；`git diff --check` 通过。本机三份现存数据库的 `PRAGMA quick_check` 均为 `ok`；当前真实库仍为 19 篇、1 条反馈，19 篇原文哈希与本地样本逐一匹配；`.env`、原文与数据库均未跟踪且已被 ignore。

`pending`：18 篇真实抽取、多文档语义质量与 Baseline 晋级验收；模块边界自动检查、统一业务服务等现有缺口仍见 AGENTS 和 README。CLI 批处理遇未捕获异常会停止后续文档，已在 README 记录，不在本次知识收尾中修改行为。

`out-of-scope`：推送、远端实时发布核对、外部参考网页可用性、全局规则和生成记忆写入、删除归档数据及旧分支。本地提交合并不等于远端发布。

保留的删除候选为 `agent/a` 至 `agent/e`，以及 `codex/core-chain`、`codex/core-chain-web`、`codex/extract-v3`、`codex/flat-web-impl`、`codex/mcp-input-impl`、`codex/mcp-schemas-impl`。已用祖先关系及 `git cherry main <branch>` 检查，没有主分支缺少的独有补丁；本次未获删除分支授权，故保留。历史计划用于追溯当轮实现及验收，不作为现役待办。

知识核对时的工作区状态：Web 调整及文档收尾尚未提交；后续提交合并按上述集成方式核对。未发现新增链接、lint、测试或构建告警。
