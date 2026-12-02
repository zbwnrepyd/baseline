# Baseline — 派发与交接

此文是后续任务可复用的协作模板；当前能力和未完成项见 `README.md`，既有架构见 `ARCHITECTURE.md`。不要重做首次开发的 Wave。

## 1. 任务书模板（主 Agent 填好后发给子 Agent）

```text
你是 Baseline 项目的 Agent <A/B/C/D>，负责 <模块名>。

工作区：<worktree 路径>，分支 codex/<任务名>，基于派发时确认的当前分支或指定契约提交。
先读 AGENTS.md，再查 ARCHITECTURE.md 和 CONTRACTS.md 中与你相关的部分。

目标：<一两句话，说明做完后系统多了什么能力>

输入：<你从哪些 Protocol 或 Repository 方法读数据>
输出：<你实现哪些 Protocol，写入哪些数据>

只可修改：<路径列表>
只读：src/baseline/domain/、src/baseline/store/，以及已存在的共享 fixture。

完成标准：
- <具体测试名> 通过
- uv run pytest -q 和 uv run ruff check . 在你的分支上通过
- <该模块特有的一两条可检查结果>

契约不够用时：不要自己改 domain/ 或 store/，把需要的最小改动告诉主 Agent，然后先用现有契约继续做能做的部分。

做完后按当前任务授权提交到你的分支，未获提交授权则保留改动并说明；按 HANDOFF.md 第 2 节写交接报告。
```

## 2. 交接报告模板（子 Agent 完成时返回）

```text
Agent：<A/B/C/D>　分支：codex/<任务名>　最后一个 commit：<hash 或未提交说明>
改动的文件：<列表>
如何运行：<命令>
测试：<通过数 / 总数>，新增 <测试名>
实现的接口：<Protocol 或函数名>
契约改动请求：<没有 / 具体字段和理由>
尚未解决、会影响集成的问题：<没有 / 具体问题>
```

## 3. Git 命令

Codex 桌面优先使用原生工作树创建、归档和恢复工具；下面是没有原生工具时的 CLI 示例。先确认基线和已有改动，不假定当前任务基于 `main`；提交、推送按当前任务授权执行。

```bash
# 派发：以下以当前 HEAD 为已确认基线，不包含未提交改动
baseline_task_base=$(git rev-parse HEAD)
git worktree add ../baseline-new -b codex/new "$baseline_task_base"

# 合入前检查是否只改了自己的路径
git diff --name-only "$baseline_task_base"...codex/new

# 合入门禁：测试通过才提交
git merge --no-ff --no-commit codex/new
uv run pytest -q
uv run ruff check .
# Web 改动同时检查
npm --prefix web test
npm --prefix web run build
# 门禁通过后按当前任务的提交授权集成；失败时先检查工作区，避免覆盖原有改动。

```

只有任务确实需要契约版本时，才由主 Agent 决定标签并通知子 Agent；更新子分支前先检查工作区和已有提交，再按任务需要选择 rebase 或其他集成方式。

## 4. 合入顺序

初始链路已集成。新任务按契约 → 各模块 → 服务集成 → 端到端验证的依赖顺序合入；Web 使用 HTTP API，MCP 注入实际查询服务。
全部合入后，在隔离临时库回归：导入 fixture → process → discover → 人工排除一个 Case → 重跑 → MCP 查询取回证据。正常 Web 和真实模型验收使用 README 指定的真实库，不加载演示数据；Fixture 回归不替代真实多文档验收。

## 5. 架构说明

运行入口与已知限制更新到 `README.md`，实现边界更新到 `ARCHITECTURE.md`，接口变化更新到 `CONTRACTS.md`。交接报告记录当前提交或未提交状态、验证命令与未验收项。
