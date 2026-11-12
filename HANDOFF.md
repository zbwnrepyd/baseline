# Baseline — 派发与交接

## 1. 任务书模板（主 Agent 填好后发给子 Agent）

```text
你是 Baseline 项目的 Agent <A/B/C/D>，负责 <模块名>。

工作区：<worktree 路径>，分支 agent/<x>，基于 tag contract-v1。
先读 AGENTS.md，再读 CONTRACTS.md 中与你相关的部分，以及 PARALLEL_PLAN.md 里你的那一节。

目标：<一两句话，说明做完后系统多了什么能力>

输入：<你从哪些 Protocol 或 Repository 方法读数据>
输出：<你实现哪些 Protocol，写入哪些数据>

只可修改：<路径列表>
只读：src/baseline/domain/、src/baseline/store/、tests/fixtures/shared/

完成标准：
- <具体测试名> 通过
- uv run pytest -q 和 uv run ruff check . 在你的分支上通过
- <该模块特有的一两条可检查结果>

契约不够用时：不要自己改 domain/ 或 store/，把需要的最小改动告诉主 Agent，然后先用现有契约继续做能做的部分。

做完后提交到你的分支，并按 HANDOFF.md 第 2 节写交接报告。
```

## 2. 交接报告模板（子 Agent 完成时返回）

```text
Agent：<A/B/C/D>　分支：agent/<x>　最后一个 commit：<hash>
改动的文件：<列表>
如何运行：<命令>
测试：<通过数 / 总数>，新增 <测试名>
实现的接口：<Protocol 或函数名>
契约改动请求：<没有 / 具体字段和理由>
尚未解决、会影响集成的问题：<没有 / 具体问题>
```

## 3. Git 命令

```bash
# 派发：每个子 Agent 一个 worktree
git worktree add ../baseline-a -b agent/a contract-v1

# 合入前检查是否只改了自己的路径
git diff --name-only main...agent/a

# 合入门禁：测试通过才提交
git merge --no-ff --no-commit agent/a
uv run pytest -q
uv run ruff check .
git commit            # 不通过则 git merge --abort

# 契约变更后：主 Agent 打新 tag，子 Agent 同步
git tag contract-v2
git rebase main       # 在子 Agent 的 worktree 里执行
```

## 4. 合入顺序

A（导入与抽取）→ B（实体与 Case）→ C（发现与反馈）→ D（UI 与 MCP）。
D 合入时让 Web 调用真实 HTTP API，并把 MCP 的测试替身换成真实 `services/`。
全部合入后跑一次完整演示：导入 fixture → process → discover → 人工排除一个 Case → 重跑 → MCP 查询取回证据。

## 5. `ARCHITECTURE.md`（验收通过后由主 Agent 生成）

内容来自真实代码，不超过两页：

- 一张模块依赖图，由实际 import 关系得出。
- 一条数据从 Document 到 Baseline 的完整例子，带真实 ID。
- 五条架构性质各自对应的测试名和通过结果。
- 并行开发记录：几个 Agent、各自改了多少文件、合入时发生了几次契约变更。
