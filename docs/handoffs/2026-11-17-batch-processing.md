# 现役资料库待处理资料批量处理交接

Agent：主 Agent。用户要求：把项目中目前待处理的资料全部处理好。本轮使用当前 checkout 和现有服务，无业务代码、契约或启动方式改动，未提交或推送。

## 处理范围与结果

现役库为 `data/core-chain.sqlite3`。处理前实际有 20 篇文档，其中 9 篇 processed、11 篇 pending；README 原快照的 19 篇、18 篇待处理已过时。本轮只对这 11 篇待处理资料调用配置的真实模型，未重抽此前已处理的 9 篇。

| 本轮资料 | 当前 Claim | 当前 Case | 未组装草稿 |
|---|---:|---:|---:|
| AI巨头们之间的资本混战 | 50 | 17 | 0 |
| Claude Fable 5.2证明了，AI可以靠代码吞噬一切 | 23 | 5 | 0 |
| DeepSeek Super-agent 与 LobeHub | 52 | 4 | 0 |
| Google 世界模型 Genie 4 | 27 | 6 | 0 |
| SpaceX上市，背后在玩什么资本游戏 | 59 | 7 | 0 |
| 一个小人物在数据江湖 | 34 | 6 | 0 |
| 京东想抓住AI带来的三个机会 | 28 | 6 | 0 |
| 从Siri到Muse，我们如何一步步把生活交给AI | 42 | 14 | 0 |
| 从生成镜头到完成作品，AI视频工具还缺什么 | 31 | 13 | 0 |
| 共生知行获数千万元融资 | 39 | 15 | 0 |
| 如果Personal Agent不只属于一个人 | 29 | 6 | 0 |
| 合计 | 414 | 99 | 0 |

全库最终为 20 篇 processed、0 篇 pending、0 篇 failed；771 条当前 Claim、192 个当前 Case、1 个 candidate Pattern、0 个 active Baseline，另有 4 个 archived 历史模式。11 篇均为 live，采用现有 v4 抽取编排，没有分段错误或异常重试任务遗留。

## 执行入口与证据修正

先通过 SQLite 在线 backup API 创建 `data/core-chain-before-process-2026-11-17-225813.sqlite3` 并检查完整性，再逐篇调用 `CommandService.process(document_id, mode="live")`。使用与 CLI 相同的业务服务，逐篇记录结果；单篇异常不阻止后续文章。所有文章首次处理均完成，无需额外重抽。

抽取后有 8 条 Claim 因引句定位未通过而待审核。经逐条阅读原文，通过 `CommandService.record_feedback` 写入 `correct_claim`：恢复换行、删除引句中模型多写的一个字、扩展重复句的正文上下文，以及恢复被拼接引句省略的中间句。所有修正均引用唯一、连续、逐字匹配的原文；不改变三元组、事件状态和来源分组。反馈原因明确记录由 Codex 核对，不冒充用户判断。修正后 AI 视频文章此前受阻的 4 份草稿均组装为 Case。

新增 8 条引句修正反馈，原有 1 条主体修正反馈完整保留。本轮 414 条 Claim 均通过引句定位和当前 review_state 检查，无新增待审核 Claim；此前 9 篇的 Claim 原样保留，其中 19 条历史待审核 Claim 不在本轮处理范围内。

详细运行报告保留在本机 `/Users/calmfish/.local/share/baseline/reports/processing-2026-11-17-225813.json`；数据库、备份和原文未加入 Git。

## 全库模式发现

抽取与修正完成后执行：

```bash
BASELINE_DB_PATH=data/core-chain.sqlite3 HF_HUB_OFFLINE=1 TOKENIZERS_PARALLELISM=false uv run --env-file .env --extra discovery baseline discover --mode live
```

嵌入使用本地已缓存的多语模型，模式复核使用已配置的真实模型；命令退出码为 0，返回 1 个模式。

- Pattern ID：`acaf0a33-32a3-53f8-af2d-2ba0e22ebcec`。
- 名称：与AMD达成合作。完整陈述：Meta和OpenAI均与AMD达成合作。
- 两个成员各有自身实际行动 Claim 和可反查的原文证据；均来自同一篇资本混战文章。
- 2 个独立主体、0 个已确认来源组，未达到默认 3 个主体、2 个来源组门槛，状态为 candidate。
- 证据等级为 pattern_only；模型说明无法确认相同机制或效果。未人为确认来源，未降低晋级门槛。

## 验证与查看

数据核验均通过：

- 20 篇文档的 ID、原文、归一正文及内容哈希与处理前备份一致；此前所有当前 Claim 内容不变。
- 本轮 11 篇均为 processed/live、无文档错误、无分段错误；414 条 Claim 的原文区间均精确匹配引句。
- 新增 99 个 Case 均有当前有效、实际发生、主体一致的行动 Claim；本轮未组装草稿为 0。
- 原有反馈完整保留；新增 8 条修正反馈及已保存结果可查询。
- SQLite `PRAGMA quick_check` 为 ok；`PRAGMA foreign_key_check` 无违规。
- 候选的全部 witness 可通过 QueryService 反查到对应 Claim 和 Document。
- 现有 API 四类分页读取均返回 200，总数依次为 20 / 771 / 192 / 1；Web 首页返回 200。

查看入口为 <http://127.0.0.1:15176/>，后端为 <http://127.0.0.1:18003/>。数据库与重启命令见 [README](../../README.md)。本轮无业务代码改动，未重跑代码测试套件；运行数据断言、接口读取和文档差异检查不替代全量语义或真实性审核。

## 交接状态

目标闭环：本轮待处理资料抽取、Case 组装、全库发现和证据读取已完成；真实 Baseline 晋级未发生。实现接口：复用现有 CommandService、QueryService，无契约改动请求。

改动文件：`README.md`、本交接报告，以及未跟踪的现役数据库；另保留本地备份和运行报告。

剩余事项：此前 19 条待审核 Claim、来源分组确认、多样本语义质量及 Baseline 晋级验收。不能把“全部文档已处理”解释为全部陈述已被证实。
