# 分模块索引设计

用户选择的「分模块索引」已实施，结果和验收见[分模块索引交接](../../handoffs/2026-11-18-module-index.md)。本页保留设计决策与契约背景；现役字段见[CONTRACTS](../../../CONTRACTS.md)，运行入口见[README](../../../README.md)。

## 目标与界面

回找内容有两条路径：模糊记忆用关键词或类似描述查询；明确线索沿收录日与来源浏览。Pattern 是每轮发现的变化，另用发现完成时间组织。

- 保留资料、Claim、Case、Pattern 四入口，使用一层紧凑主导航；不增加第二侧栏、常驻全量主体/文章面板或下拉框。
- 资料首页为上海时区收录日、匹配篇数、文章标题。日期目录分页；展开一天后按天分页加载标题，去除摘要和重复元数据。搜索条件同时作用于日期计数与日内文章。
- Claim/Case 首页为一条搜索框、完整陈述、可点击的出处与收录日、独立状态标签。主体可就地限定；来源/主体选项按需展开。保留URL、分页、原文Claim定位与返回条件。
- Claim/Case 查询默认混合精确匹配与语义相似；精确结果优先，相似命中有独立说明。相似不写入关系，不触发合并或发现。
- Pattern 默认最近完成的live发现轮次，显示新增、更新、退出本轮和无变化；退出可能是归档、替代或争议，保留实际状态。展开成员与证据。完整模式库为同页扁平切换；历史轮次按完成时间选择。无历史时如实显示未记录，允许运行发现。

## 契约

`GET /api/document-days?query=&status=&source_kind=&limit=20&offset=0` 返回：

```json
{"items":[{"day":"2026-11-16","document_count":18}],"total":3,"document_total":20,"limit":20,"offset":0,"has_more":false}
```

`browseDocuments` 增加 `collection_day=YYYY-MM-DD`；日期、计数和标题采用相同硬条件。Claim摘要增加 `document_ingested_at`。Case摘要增加 `primary_entity_id`、`sources=[{document_id,document_title,ingested_at,claim_id}]`，从仍 active 的行动 Claim 关联按文章去重；待审来源仍可查看，展示出处不替代 Case 成立资格检查。

Claim/Case列表新增 `search_mode=keyword|related`，旧客户端默认keyword；前端非空查询默认related。摘要增加 `match_kind=keyword|similar|null`。分页外壳增加可空 `search_warning`；语义提供者实际失败时保留关键词结果并说明可重试。

`GET /api/discovery-runs?mode=live&limit=20&offset=0` 返回分页完成轮：

```text
id, mode, started_at, completed_at, input_revision, pattern_ids,
new_count, updated_count, retired_count, unchanged_count,
changes: [{kind:new|updated|retired, pattern:PatternSummary,
 previous_status, members:[{case_id,subject_name}], added_case_ids, removed_case_ids, outcome_changed_case_ids,
 definition_changed, evidence_changed, promoted}]
```

存储内部另保留最终Pattern快照，HTTP不返回全量witness。无轮次返回空列表，成功零模式也保存轮次。

## 实现边界

复用现有本地多语MiniLM和Embedder协议；硬筛选先于排序，精确/别名结果优先，语义结果按余弦排序后分页。进程缓存未修改对象向量，不增加向量库、远端模型调用或新依赖。现有发现算法、抽取、清洗及人工反馈规则保持当前语义。

完成轮与模式批次在原SQLite事务内提交；失败和revision冲突一同回滚。变化比较上一完成轮的最终内容，排除version、集合顺序和中间needs_recompute造成的假变化。第一轮以已有模式作为存量基线，不补造历史；归档身份恢复属于更新。反例效果变化不减少成员数；晋级与成员变化分别记录。

## 验收

- 上海午夜两侧日期分组正确；超过20篇同日资料不会截断；筛选日计数与标题一致。
- 正文无状态前缀；来源可定位到原文；无筛选时不加载全量主体/来源选项。
- 同义描述可召回，关键词优先、硬筛选不泄漏、分页稳定、缓存失效正确；空查询不启模型；查询不改业务关系。
- 同输入重跑无假新增/更新；反馈重放后计算变化；模式与完成轮原子保存；fixture不覆盖live动态。
- 前后端相邻测试、完整检查与真实本地库浏览通过。真实发现结果按实际输出汇报，不保证每天涌现模式。
