# 2026-11-18 筛选、清洗与发现交接

Agent：主 Agent；分支 `codex/retrieval-cleaning`。本轮不自动提交或推送。前端独立 worktree 的 `2847606`、`4b768fe` 已按 web 路径集成，之后的语气、受众、同名选择及清洗预览修正由主 Agent 完成。用户已批准按推荐设计分阶段实施。

## 改动与接口

- `domain/models.py`、`domain/ports.py`：新增主体选项、原文分段和 Claim 分区/发言者，旧记录默认值兼容。
- `store/sqlite.py`、`services/query.py`、`api/server.py`：各列表适用的 AND 筛选、精确主体身份、主体/别名分页；计数与列表在同一读事务。HTTP 不支持的组合返回 400，枚举或超大 offset 返回 422。
- `ingest/cleaning.py`、`ingest/__init__.py`：结构化评论区边界、发言者归属、媒体占位与无法恢复字符标记；保留原文、hash 与 Unicode code point 坐标。
- `extract/provider.py`、`services/commands.py`：v5 输入段落 ID，引用连续原文恢复，唯一空白匹配；不进行字符纠错，不跨未选评论。`POST /api/process.include_comment_starts` 仅允许已归属评论；不确认 origin。
- `web/src/`：组合筛选和分页地址恢复，可搜索的主体/文章来源选项，Claim/Case 连续陈述；计划、否定、不确定以独立前缀保留原谓词；Case.target 不假定为宾语。文档详情新增可按类型、文字或发言者筛选的分段预览及本次评论选择，评论 Claim 可见发言者。
- 相邻测试：`tests/unit/test_browse.py`、新增 `test_cleaning.py` 与 `web/tests/`。
- 说明文件：README、CONTRACTS、BASELINE_SPEC、ARCHITECTURE、设计及实施计划。

## 当前真实资料库

运行入口仍为 <http://127.0.0.1:15176/>，API 为 18003，库 `data/core-chain.sqlite3`。重新启动：

```bash
BASELINE_DB_PATH=data/core-chain.sqlite3 uv run --env-file .env --extra discovery baseline serve-api --port 18003
```

```bash
VITE_API_URL=http://127.0.0.1:18003 npm --prefix web run dev -- --host 127.0.0.1 --port 15176
```

20 篇文档 processed，0 pending/failed；782 条当前 Claim（17 needs_review），191 个当前 Case，9 条反馈。清洗后正常执行全库 live discover 返回 0 Pattern，原 AMD 合作候选归档；现有 5 个归档历史模式、0 candidate、0 active Baseline。历史模式和证据按 ID 可读，不把旧结果伪装为本次结果。

所有文章保存了清洗预览。仅 HTML/3D 文章 `4bbfe340-5d5f-4c8d-bb23-a2850a103daf` 替换抽取：原 17 Claim/5 Case，其中 2 Claim 待审；现 28 Claim/4 Case，均有准确原文坐标、正文归属、无分段错误或未组装草稿。读者留言不再作为默认正文，但原始留言仍能展开查看。其余文章 Claim、全部原文/规范化文本/hash 及 9 条反馈逐项核对不变。

暂存验证库：`data/cleaning-validation-2026-11-18.sqlite3`。先进行真实模型验证，再复用第二次已通过的实际 live 输出，经标准 process/反馈/解析/Case 组装流程写回现役库，没有导入 fixture，也未第三次付费重抽。逐 Claim/草稿索引根据稳定 Claim ID 重建。

写回前备份：`data/core-chain-before-cleaning-2026-11-18-002903.sqlite3`。SQLite integrity_check 为 ok。仓库外运行记录位于 `/Users/calmfish/.local/share/baseline/reports/`：

- `apply-cleaning-2026-11-18.py`：核对、备份、缓存真实输出写回与完整性检查脚本。
- `verified-live-extraction-2026-11-18.json`：已验证的实际模型结果。
- `cleaning-applied-2026-11-18.json`：写回前后核对及处理报告。

## 根因、算法与维护影响

Claim 仍由配置模型进行带证据的信息抽取，Case 由明确主体与实际行动 Claim 组装；清洗解决的是“这些文字属于谁”，精确引句解决的是“是否有这段原文”，两者不能互相替代。

生产发现仍为实际行动关系视图 → 多语向量召回/分组 → 人工成员约束 → 模型整组证据复核 → 独立主体/来源门槛。Baseline 是门槛结果，不是真实性或因果性证明。此次没有更改聚类阈值或生产发现逻辑。[角色/用途与有效子组实验](../research/2026-11-18-discovery-experiment.md)已完成，不预置内容创作者、Agent 等固定模式标签。

选择保留 SQLite 查询：当前资料量实测未见需要独立搜索服务的证据。原文不改写可避免证据偏移、去重身份和反馈锚点一起失效；评论选择只对本次处理生效，重新处理默认排除。额外选项让用户能精确检索，同时暴露历史实体解析的细碎及歧义；本轮不通过按名字强合并去掩盖这些问题。

## 验证与已知边界

- `uv run pytest -q`：175 passed。
- `uv run ruff check .`：通过。
- `npm --prefix web test`：50 passed。
- `npm --prefix web run build`：通过。
- `git diff --check`：通过。
- 后端、前端与清洗规格/质量独立复核通过；覆盖读事务一致性、超大分页、同名身份、否定作用域、评论空行/数字/地区、嵌套代码围栏、重叠引句、原文坐标和未选评论隔离。

17 条历史待审仍须核对，未通过精确引句并不等于无价值，但不能自动当作有效行动证据。清洗为保守结构规则，未验收任意网站、任意编码修复；缺失或不明发言者不会猜补。当前大样本语义质量、独立来源确认、多文档真实 Baseline 晋级尚未验收。

## 发现实验结论

冻结旧库 771 Claim/192 Case，建立 21 正例对、20 反例对；各自有不同主体和精确原文证据。固定 74 Case 候选池，原视图 Top5 正例命中 17/21、反例误召 10/20；保守抽象为 15/21、10/20；双路并集 21/21、12/20。只在这 41 个手选对中计算，不代表线上精度，相关家族配对不等于独立机制。

45 成员混组提出 4 子组，反方保留 2 组/4成员，但预标注的 5 个正例对全部漏掉；其中一个通过组仍存在上位策略争议。因此没有切换生产算法，也未将实验生成组写回主库。全部 4 次远程请求约 325 秒，原始资料、标签、向量、响应及预算账本持久保存。更值得解决的是共同陈述的抽象层级、每项限定的证据和可靠的成员复核；不能只更换聚类器或放低阈值来增加数量。

## 浏览器与工作区收尾

真实 API 验证“京东主体＋planned”返回3条Claim，打开详情和证据后返回保留条件，引句准确高亮。390×844视口文档和主区均为390px，无横向溢出；ByRain搜索将256段缩为1段，保留54字原文及发言者，勾选/取消评论正常。浏览器未提交新的处理或改动反馈；仅观察到favicon.ico 404。截图和日志保存在 `/Users/calmfish/.local/share/baseline/reports/browser-2026-11-18/`。

临时前端worktree已由应用归档，变更及提交可恢复；研究提交 `4c490c3` 已按文档路径集成，根分支变更保留待查看，未自动提交或推送。发现实验指标及证据索引经另一Agent独立核对通过。
