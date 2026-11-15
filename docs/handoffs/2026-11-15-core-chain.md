# 核心链路交接 — 2026-11-15

> 历史交付记录。2026-11-16 演示入口已退役，旧库已归档；后续整理见[真实数据入口交接](2026-11-16-live-only-web.md)，现役运行方法见[README](../../README.md)。

Agent：主 Agent；分支：`codex/core-chain`；功能提交：`7e4d20c`（Web `4c32d5f`，抽取 `10a2c84`）。

## 改动文件

- Web：`web/src/main.tsx`、`types.ts`、`style.css`、`view-model.mjs`、`view-model.d.mts`、`web/index.html`、`web/tests/view-model.test.mjs`。
- 后端：`domain/models.py`、`domain/ports.py`、`extract/provider.py`、`resolve/__init__.py`、`cases/__init__.py`、`discovery/__init__.py`、`review/__init__.py`、`services/commands.py`、`services/query.py`、`store/sqlite.py`、`api/server.py`（均在 `src/baseline/`）。
- 测试：`tests/unit/test_extract_provider.py`、`test_resolve.py`、`test_cases.py`、`test_discovery.py`、`tests/integration/test_api.py`。
- 文档：`README.md`、`BASELINE_SPEC.md`、`CONTRACTS.md`、`ARCHITECTURE.md`、`docs/superpowers/plans/2026-11-15-core-chain.md`。

## 当时的运行入口

真实库：`data/core-chain.sqlite3`，Web <http://127.0.0.1:15174/>；API `127.0.0.1:18001`。重启见 README。真实模式发现使用原项目的 `discovery` 可选依赖，已执行 `uv sync --extra discovery`。

演示库：`data/core-chain-demo.sqlite3`，Web <http://127.0.0.1:15175/>；API `127.0.0.1:18002`。在运行设置选择 Fixture；和真实库分开。

旧库 `data/live-test.sqlite3` 保留。上述本地数据库不入 Git。

## 验证

- `uv run pytest -q`：97 / 97。
- `uv run ruff check .`：通过。
- `npm --prefix web test`：8 / 8。
- `npm --prefix web run build`：通过。
- 浏览器：从 Case 进入 Claim，将“他所在团队”修正为“吴恩达团队”，原文称呼与引句保留，返回原 Case 后名称同步更新。
- 浏览器：保存来源确认；排除两名模式成员并重算，独立主体变为 2 / 3，状态回到候选；重新纳入一例后保存演示状态为 Baseline（3 主体、3 来源，仍有 1 例排除）。
- 真实模型 v3：一篇 3,377 字文章，27 Claim、4 草稿 → 4 Case，无未组装项。随后使用项目默认多语嵌入与真实模型复核，保存 4 个候选 Pattern；每项独立主体 1 / 3、独立来源 0 / 2。未将虚构演示结果列为真实模型结果。
- 首次嵌入权重下载已完成并校验官方 SHA-256，模型已缓存；浏览器已读到真实候选及晋级缺项。
- 回归覆盖：代词文内解析、宾语代词不建全局别名、已建 Case 主体修正、新 Claim ID 下反馈重放、旧 Case 退出当前列表、相同草稿 ID 下错误退出和修正恢复、可选字段补齐、来源确认及实际晋级检查。

## 接口与行为

- `EntityRef.resolved_name` 保存解析名，`text` 和引句保留原文。
- `GET /api/documents/{id}/processing` 返回 Claim/草稿/Case 数、Case ID 和未组装原因；处理接口也返回这些产物。
- `PatternDTO.promotion_checks` 返回实际机制、行动证据、主体、来源检查与门槛。
- 主体与来源编辑复用 `POST /api/feedback`，主体修正后无需调用模型即可组装。
- Web 收为四阶段表格与可返回的详情；必要反馈附在对象内，空字段不占详情块。

契约改动请求：已由主 Agent 更新并集成，无待协调请求。

## 交付边界

真实多文档语义质量与 Baseline 晋级尚未验收；当前一篇真实文章不能替代独立主体及来源的样本要求。

任务前已有的 `AGENTS.md`、`README.md`、`web/README.md` 未提交改动保留。README 追加了本轮入口与校准说明，未将原有文档修改混入功能提交。两个子任务 worktree 已归档。
