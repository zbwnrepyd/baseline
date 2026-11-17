# Baseline 证据研究台

将文章中的陈述整理为可追溯的案例和模式，并保留人工审核记录。前端通过 HTTP API 访问数据；CLI、HTTP 和 MCP 使用同一套后端服务和 SQLite 数据。

## 当前界面与已保存结果

Web 采用采集优先界面：打开默认进入「收集材料」首页，粘贴一段话、文章或公开链接即可「保存并提取」或「仅保存」，标题自动取首行、来源选填；最近收集与处理状态显示在首页下方。左侧浅导航分「资料库」（资料、陈述 Claim）与「研究结果」（案例 Case、模式 / Baseline）。列表每页 20 条分页，关键词与页码保留在地址中；点击对象进入占满主区的独立详情页——资料按「提取结果／原文／处理与来源」页签阅读，长文连续阅读、证据按需定位，模式可穿透到案例、陈述与原文。Claim 可修正解析主体并保留原文称呼，来源确认和模式成员反馈放在对应对象中。

现役资料库为 `data/core-chain.sqlite3`，保留以下 2026-11-16 核对状态。日常入口为 <http://127.0.0.1:15176/>（默认打开采集首页，左侧导航进入各列表）。下文的语义验收库是另一份独立数据库。

| 对象 | 已保存状态 |
|---|---|
| 文档 | 19 篇真实资料，1 篇已处理、18 篇待处理，0 篇演示资料 |
| Claim / Case | 27 条有效 Claim、4 份草稿、4 个当前 Case |
| Pattern / Baseline | 4 个候选 Pattern、0 个 active Baseline |

19 篇正文与 `data/sample/` 文件逐一匹配。文件夹不会被自动扫描，放入文件后仍须导入。已处理的吴恩达文章使用 v3 提示词抽取，并保留一次主体修正及原文证据；另外 18 篇仅完成导入。启动或刷新服务只读取已有结果，点击处理才调用模型。

如需启动现役资料库，在两个终端分别运行，打开 <http://127.0.0.1:15176/>（默认采集首页，左侧导航进入资料列表）：

```bash
BASELINE_DB_PATH=data/core-chain.sqlite3 uv run --env-file .env --extra discovery baseline serve-api --port 18003
```

```bash
VITE_API_URL=http://127.0.0.1:18003 npm --prefix web run dev -- --host 127.0.0.1 --port 15176
```

批量抽取和全库发现分别执行；前一命令会把待处理正文发送至已配置的模型服务：

```bash
BASELINE_DB_PATH=data/core-chain.sqlite3 uv run --env-file .env baseline process --pending --mode live
BASELINE_DB_PATH=data/core-chain.sqlite3 uv run --env-file .env --extra discovery baseline discover --mode live
```

当前候选已使用多语嵌入与真实模型复核，但均未达到独立主体、来源门槛；真实多文档 Baseline 晋级尚未验收。Web 仅使用真实模型，Fixture 保留用于隔离自动化回归。导入备份、退役演示库与本轮核对见[当前交接](docs/handoffs/2026-11-16-live-only-web.md)；[导入记录](docs/handoffs/2026-11-16-local-samples.md)保留查重与原文校验结果。

### 语义修复后的真实验收库

`data/semantics-2026-11-16.sqlite3` 保存沃尔玛、京东和亚马逊三篇真实文章的 v4 live 抽取及正常 CLI 发现结果：3 篇 processed、126 条 Claim、39 个 Case、1 个候选 Pattern、0 个 active Baseline。候选完整陈述为：**零售/电商企业推出 AI 购物助手，例如沃尔玛上线 Sparky、京东发布东东。** 页面展示通用主体角色、两个具体主体和各自的 Claim 原文。

本轮发现改为从已发生的行动 Claim 构造比较材料，经原文复核才形成模式；单案例、仅一个主体或复核拒绝的组不再发布。DoorDash“拟收购 Instacart”保留为计划 Claim，不形成已发生的行动 Case。模式门槛仍为默认 3 个独立主体、2 个经确认的来源；目前候选只有 2 个主体、0 个已确认来源，不能宣称已跑通真实数据的 Baseline 晋级。

验收也暴露了未完成项：3 条 Claim 引句未通过精确匹配，关联的 1 份行动草稿未形成 Case；原文未提供的信息不会自动补齐。候选向量组若混入不相关案例，目前整组复核拒绝，尚不自动寻找其中有效子组。相似度默认值 0.75 只作召回阈值，不是质量分数，未作大样本校准。根因、反对意见、图数据库取舍与证据 ID 见[语义修复交接](docs/handoffs/2026-11-16-semantic-patterns.md)。

旧验收库 `data/validation-2026-11-16.sqlite3` 保留修复前的 164 Claim、44 Case、37 个候选，其中 31 个是单案例，另有复核拒绝仍保存的问题。这是历史缺陷样本，不能作为 37 个有效模式使用；当时的实验过程见[处理链路交接](docs/handoffs/2026-11-16-processing-repair.md)。

如需单独查看这份验收库，可在不同端口启动，打开 <http://127.0.0.1:15178/>：

```bash
BASELINE_DB_PATH=data/semantics-2026-11-16.sqlite3 uv run --env-file .env --extra discovery baseline serve-api --port 18004
```

```bash
VITE_API_URL=http://127.0.0.1:18004 npm --prefix web run dev -- --host 127.0.0.1 --port 15178
```

抽取结果保存后，重新发现不会再次抽取文章：

```bash
BASELINE_DB_PATH=data/semantics-2026-11-16.sqlite3 uv run --env-file .env --extra discovery baseline discover --mode live
```

旧抽取结果没有 `event_status` 时，不推定已经发生；须重抽或人工修正后参与新的发现。旧模式保留按 ID 查询，但退役项默认不在模式列表展示；缺少完整陈述的历史对象会提示重新发现。

## 全新环境（空库）

需要 Python 3.12、[uv](https://docs.astral.sh/uv/) 和 Node.js（20.19+ 或 22.12+）。以下命令分别在项目根目录的两个终端运行：

```bash
uv sync --extra discovery
uv run baseline init
uv run --extra discovery baseline serve-api
```

```bash
npm ci --prefix web
VITE_API_URL=http://127.0.0.1:8000 npm run dev --prefix web
```

打开 Vite 输出的本地地址，导入正文或链接后点击处理。后端默认监听 `127.0.0.1:8000`，前端开发代理默认指向 `http://localhost:8000`；上面的命令通过 `VITE_API_URL` 将其指定为 IPv4 地址。开发代理可通过该变量指定其他后端；打包后的前端仍请求相对路径 `/api`，部署时需由同源服务转发。数据库默认为 `data/baseline.sqlite3`，可通过 `BASELINE_DB_PATH` 指定其他位置；查看本机已导入的 19 篇文档请使用上面的 `core-chain.sqlite3` 启动命令。

## 切换 SQLite 文件与存储接口

保留当前应用时，通过后端启动环境变量 `BASELINE_DB_PATH` 选择数据库；前端不持有数据库连接。停止当前后端后，在项目根目录执行，例如：

```bash
BASELINE_DB_PATH=/absolute/path/my-library.sqlite3 uv run --env-file .env --extra discovery baseline serve-api --port 18001
```

将路径换成实际文件位置。不存在的文件会初始化为新库；切回 `data/core-chain.sqlite3` 即恢复现役库视图，不会复制或迁移数据。相对路径以进程工作目录为准。切换需要重启后端并刷新前端；CLI 和 MCP 也必须配置相同路径，才能访问同一份数据。移动数据库文件时应先停止访问它的进程，避免遗漏 SQLite WAL 中的数据。

处理和查询使用 `domain/ports.py` 的 `Repository` 接口；HTTP 工厂支持 `create_app(repository=...)` 注入。当前只有 SQLite 适配器，换数据库类型仍需实现该接口并接入启动入口，不能把 PostgreSQL 地址填入文件路径。新适配器还需满足稳定 ID、历史证据保留、反馈重放与事务要求；仅实现同名方法不足以保证行为一致。

`tests/integration/test_repository_boundary.py` 验证文件切换、隔离和重新打开，以及只暴露仓储接口时的模拟处理与 HTTP 取证。它不替代第二种数据库或真实模型验收。直接修改关系表不会自动同步 JSON 对象及派生结果；当前不支持将任意既有表结构作为资料库使用。详细检查见[存储接口与功能审计](docs/handoffs/2026-11-16-storage-audit.md)。

## 真实模型

在运行后端的终端中设置兼容 OpenAI Chat Completions 的服务地址和模型名；需要认证时在环境中另行设置 `MODEL_API_KEY`：

```bash
export MODEL_BASE_URL='https://your-provider.example/v1'
export MODEL_NAME='your-model-name'
uv run baseline serve-api
```

地址和名称只是占位示例；后端读取进程环境变量，不会自动加载 `.env`。在 Web 点击处理后，文章会发送至所配置的模型服务。模式发现还需要安装可选依赖 `uv sync --extra discovery`，首次使用时嵌入模型可能需要下载。没有配置模型时会明确报错。

如果配置已保存在本机 `.env`，可显式加载后启动：

```bash
uv run --env-file .env baseline serve-api
```

需要真实模式发现时，改用 `uv run --env-file .env --extra discovery baseline serve-api`，显式启用可选依赖。

## 命令与接口

- `uv run baseline process --pending --mode live`：处理待处理文档。也可指定 `--document-id`。
- `uv run baseline discover --mode live`：对已有案例发现模式。
- `uv run baseline serve-mcp`：启动标准输入输出 MCP 服务，支持输入并处理资料、显式发现模式、读取对象与证据。
- 本地 API 文档：启动后访问 `http://127.0.0.1:8000/docs`。
- 分页列表与来源选项：`GET /api/library/{kind}`（`documents|claims|cases|patterns`）与 `GET /api/origin-groups`，返回 `{items, total, limit, offset, has_more}` 摘要分页，不返回原文全文或 witness 全量；打开详情用原 `/api/{kind}/{id}` 读取全文。
- 检查：`uv run pytest -q`、`uv run ruff check .`、`npm run build --prefix web`。

人工标记排除、重新纳入、反例、重命名，以及模式级合并/拆分等决定会保存并在重新发现时重放。案例级结构操作可用 `GET /api/cases/{id}/drafts` 查看草稿，向 `POST /api/feedback` 提交：合并以保留 Case 为 target，使用 `operation=merge_cases` 与 `payload={"case_id":"被合并 Case 的 ID"}`；拆分使用 `operation=split_case` 与 `payload={"draft_ids":["迁出草稿 ID"]}`。来源分组须经过人工确认；未知来源不会自动算作独立信源。Web 文档详情可确认独立来源或选择与另一文档同源；API 也可用 `POST /api/feedback` 提交 `{"target_type":"document","target_id":"文档 ID","operation":"set_origin_group","payload":{"origin_group_id":"人工确认的原始来源 ID"}}`，然后重新运行发现；同一原始来源应使用相同 ID。陈述有来源不代表内容已证实，模式晋级也不证明效果或因果关系。

### 接入本地 MCP 客户端

以下为本机示例，将客户端的 MCP 配置文件中对应的 `mcpServers` 条目按客户端要求添加：

```json
{
  "mcpServers": {
    "baseline": {
      "command": "/Users/calmfish/.local/bin/uv",
      "args": ["--directory", "/Users/calmfish/dev/projects/贝时莱项目", "run", "--env-file", ".env", "--extra", "discovery", "baseline", "serve-mcp"],
      "env": {"BASELINE_DB_PATH": "/Users/calmfish/dev/projects/贝时莱项目/data/core-chain.sqlite3"}
    }
  }
}
```

路径按实际机器和所需数据库修改；示例使用现有 `.env` 加载模型配置，不在客户端配置中写入密钥。接入后使用 `import_and_process_document` 输入标题与正文或 URL；再按需调用 `discover_patterns` 对**全库** Case 重新发现模式，两者均传 `mode=live`。`list_documents` 可分页列出已有文档；`get_document`、`get_case`、`get_evidence_batch` 可读取产物和证据，原有搜索工具仍可使用。输入和文档读取结果中的 `ui_path` 可接在 Web 地址后，直接打开对应文档。

输入或处理发生部分错误时，MCP 会保留已导入文档和已有产物，调用方须检查结果中的 `errors`；批量证据也分别返回 `results` 与 `errors`。HTTP 的 `POST /api/process` 部分失败返回 422，其 `detail` 包含完整处理报告；`GET /api/claims/{id}` 和 `POST /api/evidence/batch` 可读取 Claim 和批量证据。

MCP 的 `search_cases`、`search_baselines` 支持 `limit`、`offset` 并返回 `has_more`；Web 列表使用 `/api/library/{kind}` 按页读取摘要，详情按需读取。

模式状态 `needs_recompute` 表示待重新计算，`disputed` 表示有争议或无法唯一确定后继。旧数据库中的 `disputed` 曾同时表示两种情况，需重新发现或人工检查，无法可靠自动区分。

## 当前限制

- 原资料库验证覆盖一篇文章的 v2/v3 抽取、组装、证据追溯和一次 Web 主体修正。新验收库完成三篇文章的 v4 抽取与一个有主体、有原文支持的候选发现；尚未验收多样本语义质量与真实数据自动晋级。来源分组仍需确认。
- 实体解析仍不保证母子公司、产品归属与组织别名均正确。原文没有的归属关系不会补写；图数据库也不能自动产生这些证据。当前模式只表达共同做法，不自动证明收益或因果机制。
- Web 暂不支持文件或 CSV 上传；CSV 导入仅有 Python 函数。当前检索为字符串匹配，语义检索尚未实现。
- 案例级合并、拆分目前仅提供 API，尚无前端操作界面；仅支持同主体、草稿证据完整且无既有 Pattern 关联或 Case 反馈的情况。跨主体、已有模式关联、共享证据、重复结构调整等会明确拒绝，不会自动迁移复杂关联。
- 人工上游修正在重抽后先重放，再用于主体解析与 Case 组装；重抽产生新 Claim ID 时按原文锚点匹配反馈。如果无法唯一匹配原陈述，系统会报错并要求人工处理。当前重放尚不是批量事务。
- CLI 的 `process --pending` 遇到未捕获异常会停止后续文档；已保存产物仍可查看，失败文档可用 `--document-id` 单篇重试。
- 本地文档和数据库不会加入 Git。Fixture 仅用于隔离测试，不作为真实业务结果。
