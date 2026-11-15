# 扁平界面与智能体接入交接

Agent：主 Agent、Web、MCP　分支：`codex/core-chain`

改动文件：`web/src/` 与 `web/tests/`；`src/baseline/` 下的领域类型、服务、HTTP、MCP、CLI 和发现；相邻测试；`README.md`、`BASELINE_SPEC.md`、`CONTRACTS.md`、`ARCHITECTURE.md` 和实施计划。

如何运行：真实样本和 MCP 接入的现役方法见[README](../../README.md)；输入并处理后需显式发起全库模式发现。当时的演示入口已于 2026-11-16 退役，后续整理见[真实数据入口交接](2026-11-16-live-only-web.md)。

测试：`uv run --extra discovery pytest -q` 106 passed；`uv run ruff check .` 通过；`npm --prefix web test` 16 passed；`npm --prefix web run build` 通过。浏览器检查真实样本的 Case、Claim、原文及刷新恢复；独立临时演示库检查反馈、待重算和重新发现。真实 stdio 客户端与 HTTP 同库测试覆盖输入、处理、来源确认、发现与批量取证。

实现接口：MCP 新增 `import_and_process_document`、`discover_patterns`、`list_documents`、`get_document`、`get_case`、`get_evidence_batch`；HTTP 新增单条 Claim 和批量证据读取。`PatternDTO.status` 新增 `needs_recompute`；部分处理失败的 HTTP 422 返回完整报告。

契约改动请求：无，已同步 `CONTRACTS.md`。旧数据库中的 `disputed` 曾混合待重算与有争议两种含义，不能可靠自动区分。真实多文档 Baseline 晋级仍未验收；旧记录的抽取模式可能为空。
