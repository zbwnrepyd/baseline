# 采集优先界面交接

Agent：主 Agent + 两个 UI 子 Agent（reader、library）。基于 `main` 工作区现有未提交改动继续，本轮未创建 worktree、分支或 commit（延续上轮「采集优先」方案的实施中途状态；上轮已提交/未提交的边界以 Git 历史为准）。

## 用户要求与实现

用户要解决的是「小窗口看不清楚」和「录入太复杂」，根因是旧界面把「同时可访问」做成了「同时挤在屏幕」，列表、详情、原文各占一个带独立滚动的小窗。按已确定的「浅层导航 + 独立详情页 + 列表分页 + 单一录入入口」方案落地：

- **采集首页**（默认打开）：一个大输入框，自动识别单个 HTTP(S) 链接或文本；「保存并提取」与「仅保存」两个动作，⌘/Ctrl+Enter 提交；标题自动取首行、来源选填；保存成功即恢复输入以连续采集，提取结果随后更新对应记录，最近 5 条与处理状态显示在下方。保存快照保护：只有当前草稿仍等于提交版本才清空。
- **浅导航**：左侧「资料库」（资料、陈述 Claim）与「研究结果」（案例 Case、模式 / Baseline），分组仅导航，不新增目录表。
- **独立详情页**：点击列表任一行进入占满主区的阅读页，资料按「提取结果／原文／处理与来源」页签、案例按「案例／证据」、模式按「概览／案例与反例／证据与门槛」；长文连续阅读，原文引句高亮定位，证据按需直达；每页单一主滚动区，移除旧的多层 `max-height` 小窗。
- **列表分页**：四类对象经 `GET /api/library/{kind}` 在 SQLite 内筛选、排序、分页返回摘要（每页 20 条），打开详情才读全文；前端不再启动时拉全库或 `collectPages`。
- 关键词与页码、当前对象进入 URL，浏览器前进后退可走「模式 → 案例 → 陈述 → 原文」的穿透路径；旧 `?view=documents&document=…&document_claim=…` 与 MCP `ui_path` 深链继续打开正确对象。

## 改动文件

后端（上轮已改，本轮核对未动）：`src/baseline/api/server.py`、`src/baseline/domain/models.py`、`src/baseline/domain/ports.py`、`src/baseline/services/commands.py`、`src/baseline/services/query.py`、`src/baseline/store/sqlite.py`、`tests/unit/test_browse.py`（新增）。

前端：`web/src/main.tsx`（重写为应用壳）、`web/src/style.css`（重写，保留共用工具类、移除多层滚动）、`web/src/types.ts`、`web/src/api.ts`（新增）、`web/src/ui.tsx`（新增共享呈现）、`web/src/navigation.mjs/.d.mts`、`web/src/view-model.d.mts`（放宽 `promotionMissing` 签名）、`web/src/capture/*`、`web/src/reader/ReaderPage.tsx`+`reader.css`（新增）、`web/src/library/LibraryPage.tsx`+`library.css`（新增）、`web/tests/capture.test.mjs`、`web/tests/navigation.test.mjs`。

文档：`README.md`、`ARCHITECTURE.md`、`CONTRACTS.md`、`docs/handoffs/2026-11-17-capture-first-ui.md`（本交接）。

## 契约改动

- 新增 `GET /api/library/{kind}`（`documents|claims|cases|patterns`）与 `GET /api/origin-groups`，统一返回 `BrowsePage<T> = {items, total, limit, offset, has_more}`；摘要 DTO 为 `DocumentSummaryDTO`、`ClaimSummaryDTO`、`CaseSummaryDTO`、`PatternSummaryDTO`、`OriginGroupDTO`，不返回原文全文与 witness 全量，筛选/计数在 SQLite 内完成。旧 `/api/documents`、`/api/claims`、`/api/cases`、`/api/patterns` 与 MCP 保持可用。
- `CommandService.import_document` 在正文无标题时取首个非空行（截 40 字）作为标题，HTTP 与 MCP 共用；重复导入不覆盖既有标题。`DocumentImport.title` 已可选。
- `promotionMissing` 的 `.d.mts` 签名从 `Pattern` 放宽为结构型 `{status, promotion_checks?}`，供 `PatternSummary` 复用（该函数只读这两个字段）。

## 如何运行

现役重启、批处理与 MCP 命令统一见[README](../../README.md)。默认地址打开即采集首页，左侧导航进入各列表；旧深链继续可用。列表读取是只读 GET，切换数据库仍用 `BASELINE_DB_PATH`。

## 验证

- `uv run pytest -q`（经 `.venv/bin/python -m pytest -q`）：153 / 153 通过。
- `uv run ruff check .`：全部通过。
- `npm --prefix web test`：26 / 26 通过。
- `npm --prefix web run build`：`tsc --noEmit` 与 Vite 构建通过（27 个模块）。
- 真实库冒烟（`data/core-chain.sqlite3`，只读）：`/api/library/documents|claims|cases|patterns` 分别返回 total 19 / 27 / 4 / 4，与 README 快照一致；`/api/origin-groups` total 0；文档摘要不含 `raw_text`/`normalized_text`。
- 本轮未做浏览器逐屏人工核对（无浏览器上下文）；类型检查、构建、单测与真实 API 冒烟已覆盖契约与数据路径，视觉以 CSS 构建与子 Agent 报告为准。

## 剩余状态与影响

- 界面简化未改变业务状态语义：保存、提取、案例组装、模式发现仍分别表达；全库模式发现仍是单独操作（模式列表「发现模式/重新计算」按钮）。
- 来源未知仍不阻止保存，也不增加独立来源数；`needs_recompute`/`需核对`/处理失败等提示保持就近可见。
- 已知未覆盖：文件/CSV 上传、案例合并拆分界面、语义检索仍缺（与上轮一致，见 README「当前限制」）。
- `view-model.mjs` 中 `selectDetail`/`detailLocationFromSearch`/`detailLocationSearch`/`currentPatterns`/`caseIncludesClaim`/`originLabel`/`confirmedOrigins` 已无调用方，保留为死代码；未删除以免本轮扩大改动面，后续可清理。
