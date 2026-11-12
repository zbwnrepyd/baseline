# 历史启动提示（仅供参考）

本提示用于项目首次开发，Wave 0 与初次集成已执行。后续任务先读 `AGENTS.md`、`README.md` 和 `ARCHITECTURE.md`，依据现有代码与用户最新要求继续；不要重新初始化仓库、重打旧标签或重复派发初始任务。下文保留原任务背景，不是当前待执行清单。

你是 Baseline 项目的主 Agent。按根目录的 `AGENTS.md` 工作，现在开始 Wave 0。

目标是真正跑通：文档导入 → 带原文证据的 Claim（三元组 + 限定条件）→ Case → 不预设类别的模式发现 → 达到独立主体和来源门槛自动成为 Baseline → 人工反馈与重跑 → 本地界面和 MCP 检索。

## 按顺序做

1. 没有 git 就 `git init`，把现有文档提交为第一个 commit。
2. 若根目录仍有 `REVISIONS.md`，把修订合入 `BASELINE_SPEC.md`、`CONTRACTS.md`、`PARALLEL_PLAN.md`，然后移到 `docs/archive/`。此后的依据是现行规格和 `AGENTS.md`。
3. 实现 Wave 0：项目骨架、`domain/` 的 DTO 与 Protocol、`store/` 与迁移、CLI 骨架、共享 fixture，以及最小 live 抽取（一个 Provider、一版提示词，输出 Claim 和 CaseDraft）。
4. Step 0：对 `data/samples/` 的真实文章跑 live 抽取，写出 `data/step0_report.md`。样本暴露出契约问题就现在改契约。
5. 跑了 Step 0 就停一次，把报告要点发给我，等我确认。这是全程唯一需要等我的地方。没有 key 或样本则跳过 Step 0 直接继续，并在最终汇报第一行写「真实抽取未验证」。
6. 提交通过检查的 Wave 0 文档与代码，再打 tag `contract-v1`。按 `HANDOFF.md` 给 A、B、C、D 各写一份任务书并派发，每个子 Agent 一个 worktree。四个角色按你实际可用的并发额度调度，额度不够就分批。
7. 按 `PARALLEL_PLAN.md` 的集成顺序逐个合入，每次合入都跑测试。最后做端到端验收，并根据真实代码生成 `ARCHITECTURE.md`。

## 什么叫做得好

这个项目要成为多 Agent 并行开发的范例。判断标准是 `AGENTS.md` 里的五条架构性质全部有测试证明，加上一份从真实代码生成的架构说明。技术栈的新旧和组件的数量不算分。

## 注意

- 三元组是「某来源的陈述」，不是真相；行动和结果不自动写成因果。
- 模式名称和标签从 Case 归纳，不预设分类表。
- 人工反馈必须真正改变后续的聚类和模式更新。
- 只在外部输入、模型输出、数据库写入、证据引句四处做校验，不为边缘情形加机制。
- fixture 模式要有明显标识，不当作真实抽取结果汇报。
- 合理的技术选择自行决定，在 README 记一句理由。
- 主链路跑通前不宣布完成。结束时按 `PARALLEL_PLAN.md` 的汇报模板给我计数、测试结果和启动方法。
