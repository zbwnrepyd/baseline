# 界面最小修复交接

Agent：主 Agent（含 Reader、资料列表独立子任务）　分支：main　最后一个 commit：a9d1d4a；本次改动未提交。

改动的文件：`web/src/main.tsx`、`web/src/types.ts`、`web/src/library/LibraryPage.tsx`、`web/src/reader/ReaderPage.tsx`、`web/src/reader/reader-helpers.mjs`、`web/src/reader/reader-helpers.d.mts`、`web/src/ui.tsx`、`src/baseline/store/sqlite.py`、`CONTRACTS.md`、`README.md`，以及相邻前后端回归测试。工作区还保留了此前界面实现的未提交改动。

如何运行：按 README 的日常入口，后端使用 `data/core-chain.sqlite3` 和 18003 端口，前端使用 15176 端口。

测试：`uv run pytest -q` 159/159；`uv run ruff check .`、`npm --prefix web test`（31/31）、`npm --prefix web run build` 和 `git diff --check` 通过。隔离临时库使用本地模拟模型验证保存、处理、切页、草稿保留、来源定位和超过 100 个来源的分页；未调用真实模型或写入日常资料库。

实现的接口：沿用现有浏览、处理和反馈接口；修正资料关联、搜索和前端导航及处理状态。

契约改动请求：无新增接口；`CONTRACTS.md` 记录现有浏览关系与搜索语义。

尚未解决、会影响集成的问题：无已知阻塞；本次未进行真实模型抽取验收。日常库只读检查为 19 篇。
