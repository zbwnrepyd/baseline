# 核心链路实施计划

> 已完成的历史计划，实施结果见[当轮交接](../../handoffs/2026-11-15-core-chain.md)。当前运行入口与剩余验收以[README](../../../README.md)为准。

> **For agentic workers:** Use subagent-driven-development to implement the independent extraction and Web tasks; shared contracts, services and integration belong to the main agent.

**Goal:** 用户能看见 Document → Claim → Case → Pattern/Baseline 的产物，修正主体与来源，并重新计算。

**Architecture:** 保留 React / FastAPI / SQLite。新增字段向后兼容，使用既有反馈日志保存人工修改；不增加数据库服务或独立审核流程。

**Tech Stack:** Python / Pydantic / FastAPI / pytest；React / TypeScript / Vite。

## 1. 契约与后端

- [x] `domain/models.py`：EntityRef.resolved_name；DocumentProcessingDTO、CaseBuildIssue、PromotionCheck；PatternDTO.promotion_checks。
- [x] `resolve/__init__.py`：按解析名统一主体，代词不注册全局别名，未解析代词保留待处理。
- [x] `cases/__init__.py`：按归一主体匹配草稿，提供可复用的未形成原因。
- [x] `services/query.py` 与 `api/server.py`：GET /api/documents/{id}/processing；返回计数、Case ID 和未形成原因。
- [x] `services/commands.py`：处理返回上述结果；修改 Claim 后重新解析和组装，无需调用模型。
- [x] `discovery/__init__.py`：保存机制、证据、独立主体及来源四项实际检查结果。
- [x] 用 `tests/unit/test_resolve.py`、`test_cases.py` 和 `tests/integration/test_api.py` 验证文内主体、漏建原因、来源确认、晋级与反馈重放。

## 2. 抽取

- [x] 在 `extract/provider.py` 要求保留原文提及、给出有上下文依据的 resolved_name，并让 Claim 与 Case 草稿使用一致的主体。
- [x] 有依据才填时间、背景和结果，不为填满 UI 编造内容；用 `test_extract_provider.py` 验证解析及提示词请求。

## 3. Web

- [x] `web/src/` 统一四阶段导航与表格；删除口号、装饰块、独立审核/搜索页面。
- [x] 文档详情可见原文、来源确认、Claim/Case 入口与未形成原因。
- [x] Claim 可见原文称呼和解析主体；主体修正提交现有 correct_claim 反馈。
- [x] Case 以一行一个对象展示，详情仅显示有值字段，并按证据角色呈现 Claim；关联跳转可返回原位置。
- [x] Pattern/Baseline 展示成员、实际晋级条件、发现/重算与就地排除/纳入。

## 4. 集成验收

- [x] 逐模块运行最快相关测试，合入后运行 `uv run pytest -q`、`uv run ruff check .`、`npm --prefix web test`（若已有）、`npm --prefix web run build`。
- [x] 用保留的真实数据库检查处理报告、主体修正与追溯；用独立演示库验收来源确认、晋级、排除和重算，不将演示称为真实模型验证。
- [x] 用浏览器检查文档→Claim→Case→Pattern 的布局、关联与返回；更新 README、BASELINE_SPEC、CONTRACTS、ARCHITECTURE 及交接报告。
