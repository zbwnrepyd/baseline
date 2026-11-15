# 本地 19 篇文档导入交接

Agent：主 Agent；分支：`codex/core-chain`；检查时 HEAD：`d27f5b6`。本轮未创建提交。

## 原因与最小修复

用户反馈本地 19 篇文档没有体现在项目中。核对 `data/sample/`，共有 19 篇、19 个不同内容哈希；当前真实库 `data/core-chain.sqlite3` 只有吴恩达文章，其他 18 篇从未导入。页面读取数据库，不扫描本地目录。前端文档列表与 HTTP 接口没有分页或状态过滤导致的遗漏。

通过当前后端 `POST /api/documents` 逐篇导入缺少的 18 篇，标题取正文第一行，原文完整保留，按规范化正文哈希查重。新文档为 `pending`，没有调用模型或执行模式发现；原有文章及其处理结果、人工反馈保持原样。

## 改动文件

- `README.md`：追加实际导入状态、入口、后续批处理命令及备份位置；保留此前未提交内容。
- `docs/handoffs/2026-11-16-local-samples.md`：本交接。
- 本地数据：`data/core-chain.sqlite3` 新增 18 篇文档；导入前备份 `data/core-chain-before-local-import-2026-11-16.sqlite3`。数据库与备份均不入 Git。

没有业务代码或契约改动；子 Agent 只读排查文档列表和代理配置，无文件修改。

## 如何运行与查看

打开 <http://127.0.0.1:15174/?view=documents>，必要时点击刷新。重启命令见 README，真实 API 为 `127.0.0.1:18001`，使用 `data/core-chain.sqlite3`。默认 `data/baseline.sqlite3` 仍是独立空库，演示库保持独立。

批处理待处理文档的命令为：

```bash
BASELINE_DB_PATH=data/core-chain.sqlite3 uv run --env-file .env baseline process --pending --mode live
```

这会调用已配置模型，本次未执行。新文档抽取后再按需运行 README 中的全库模式发现命令。

## 验证

- 导入前假设：文件未入库或页面连接了其他数据库。检查四份本地数据库、真实 API 与前端代理，确认当前真实库仅有一篇；排除前端隐藏文档。
- 导入后 19 / 19 篇本地正文与 API 的内容哈希及原文逐一匹配；文档状态为 1 篇已处理、18 篇待处理。
- 原文档 DTO 逐字段相同；Claim、草稿、Case、关联、Pattern、版本及反馈表导入前后逐行相同。
- API 与前端代理均返回 19 篇；浏览器实际显示 Document 19、Claim 27、Case 4、Pattern / Baseline 4，以及新增文档的待处理状态。
- `uv run pytest -q tests/unit/test_ingest.py tests/integration/test_api.py -k 'import'`：4 / 4 通过，15 项未选择；无新增测试，未改业务行为。

实现接口：复用现有 `POST /api/documents`，无新增接口。契约改动请求：无。

## 剩余状态

文档可见性问题已解决；18 篇仍需真实抽取，尚未参与 Claim、Case 或 Pattern 生成。真实多文档语义质量与 Baseline 晋级仍未验收。
