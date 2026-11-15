# Baseline 证据研究台

将文章中的陈述整理为可追溯的案例和模式，并保留人工审核记录。前端通过 HTTP API 访问数据；CLI、HTTP 和 MCP 使用同一套后端服务和 SQLite 数据。

## 当前界面与已保存结果

Web 以文档、Claim、Case 和 Pattern / Baseline 平级展示，每行一个对象。选中对象后，关联 Case、Claim 和原文可同时保留；文档处理后直接显示产物与未形成 Case 的原因。Claim 可修正解析主体并保留原文称呼，来源确认和模式成员反馈放在对应对象中。

本机新版入口：<http://127.0.0.1:15174/>。真实样本保存在 `data/core-chain.sqlite3`：2026-11-15 使用 v3 提示词重抽一篇 3,377 字文章，得到 **27 条 Claim、4 份草稿、4 个 Case**，无组装失败；其中一条“他所在团队”已通过 Web 主体修正关联为“吴恩达团队”，并验证 Case 同步更新、引句保留。这个库只保留真实资料。启动服务只读取已有结果，点击重新处理才会调用模型。

本地 `data/sample/` 的 **19 篇文档现已全部导入**这个真实库：1 篇已处理，18 篇待处理。此前只导入了上面的吴恩达文章；文件夹不会被自动扫描，放入本地文件不等于入库。本次通过现有正文导入接口按内容去重补齐，没有执行新的模型抽取；因此当前仍为 27 条有效 Claim、4 个当前 Case、4 个候选 Pattern。刷新新版页面即可查看全部文档及原文。导入前备份为 `data/core-chain-before-local-import-2026-11-16.sqlite3`。

需要批量抽取其余待处理文章时，在项目根目录运行 `BASELINE_DB_PATH=data/core-chain.sqlite3 uv run --env-file .env baseline process --pending --mode live`；此命令会将待处理正文发送到已配置的模型服务。完成后可运行 `BASELINE_DB_PATH=data/core-chain.sqlite3 uv run --env-file .env --extra discovery baseline discover --mode live` 对全库 Case 重新发现模式。两条命令均未在本次导入补齐中执行。

重启新版，在两个终端分别运行：

```bash
BASELINE_DB_PATH=data/core-chain.sqlite3 uv run --env-file .env --extra discovery baseline serve-api --port 18001
```

```bash
VITE_API_URL=http://127.0.0.1:18001 npm --prefix web run dev -- --host 127.0.0.1 --port 15174
```

虚构演示库为 `data/core-chain-demo.sqlite3`，入口 <http://127.0.0.1:15175/>；2026-11-16 核对时有 1 个 Baseline、3 个独立主体及 3 组独立来源。真实 Case 已使用多语嵌入与真实模型复核，保存 4 个候选 Pattern；每项显示独立主体 1 / 3、独立来源 0 / 2。真实多文档 Baseline 晋级尚未验收。

重启演示时分别运行 `BASELINE_DB_PATH=data/core-chain-demo.sqlite3 uv run baseline serve-api --port 18002` 与 `VITE_API_URL=http://127.0.0.1:18002 npm --prefix web run dev -- --host 127.0.0.1 --port 15175`；页面顶部“下次运行”选择“演示 Fixture”。以上本地数据库不入 Git。

## 本地运行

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

打开 Vite 输出的本地地址。首页「加载演示数据」使用四份明确标注的虚构资料；它不是模型抽取结果。后端默认监听 `127.0.0.1:8000`，前端开发代理默认指向 `http://localhost:8000`；上面的命令通过 `VITE_API_URL` 将其指定为 IPv4 地址。开发代理可通过该变量指定其他后端；打包后的前端仍请求相对路径 `/api`，部署时需由同源服务转发。数据库默认为 `data/baseline.sqlite3`，可通过 `BASELINE_DB_PATH` 指定其他位置。

## 真实模型

在运行后端的终端中设置兼容 OpenAI Chat Completions 的服务地址和模型名；需要认证时在环境中另行设置 `MODEL_API_KEY`：

```bash
export MODEL_BASE_URL='https://your-provider.example/v1'
export MODEL_NAME='your-model-name'
uv run baseline serve-api
```

地址和名称只是占位示例；后端读取进程环境变量，不会自动加载 `.env`。选择 Live 后，输入文章会发送至所配置的模型服务。真实模式的模式发现还需要安装可选依赖 `uv sync --extra discovery`，首次使用时嵌入模型可能需要下载。没有配置模型时不会自动伪造真实抽取；演示模式也不能处理任意文章。

如果配置已保存在本机 `.env`，可显式加载后启动：

```bash
uv run --env-file .env baseline serve-api
```

需要真实模式发现时，改用 `uv run --env-file .env --extra discovery baseline serve-api`，显式启用可选依赖。

### 查看已保存的真实样本

本机于 2026-11-14 将一篇 3,377 字文章的真实抽取结果保存在 `data/live-test.sqlite3`：63 条 Claim、6 个 Case，证据 API 查询通过。这个库独立于默认数据库；本地文章和数据库均不入 Git，其他电脑需自行导入。

在项目根目录的两个终端分别运行以下命令，即可打开同一批已保存的结果；启动服务不会重新调用模型：

```bash
BASELINE_DB_PATH=data/live-test.sqlite3 uv run --env-file .env baseline serve-api --port 18000
```

```bash
VITE_API_URL=http://127.0.0.1:18000 npm run dev --prefix web -- --host 127.0.0.1 --port 15173
```

打开 <http://127.0.0.1:15173/>，点击「Claim」查看三元组，再点「查看原文」打开证据；点击「Case」查看行动、解释、结果及关联证据。「Claim」页可按文档筛选；这是旧 v2 结果，库中另有演示资料时，总数不等于真实样本条数。界面的运行模式影响下一次操作；新处理的文档会记录最近一次抽取模式，旧结果可能未记录。

服务已运行时直接访问页面即可。真实样本库不应继续加载演示或执行 Fixture 发现；演示请使用下文的独立数据库配置。

## 命令与接口

- `uv run baseline process --pending --mode live`：处理待处理文档。也可指定 `--document-id`。
- `uv run baseline discover --mode live`：对已有案例发现模式；`fixture` 仅适用于演示数据。
- `uv run baseline serve-mcp`：启动标准输入输出 MCP 服务，支持输入并处理资料、显式发现模式、读取对象与证据。
- 本地 API 文档：启动后访问 `http://127.0.0.1:8000/docs`。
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

路径按实际机器和所需数据库修改；示例使用现有 `.env` 加载模型配置，不在客户端配置中写入密钥。若只使用演示数据且没有 `.env`，移除 `--env-file` 和 `.env` 两项，并指向独立演示数据库。接入后使用 `import_and_process_document` 输入标题与正文或 URL；再按需调用 `discover_patterns` 对**全库** Case 重新发现模式。`list_documents` 可分页列出已有文档；`get_document`、`get_case`、`get_evidence_batch` 可读取产物和证据，原有搜索工具仍可使用。输入和文档读取结果中的 `ui_path` 可接在 Web 地址后，直接打开对应文档。

输入或处理发生部分错误时，MCP 会保留已导入文档和已有产物，调用方须检查结果中的 `errors`；批量证据也分别返回 `results` 与 `errors`。HTTP 的 `POST /api/process` 部分失败返回 422，其 `detail` 包含完整处理报告；`GET /api/claims/{id}` 和 `POST /api/evidence/batch` 可读取 Claim 和批量证据。

MCP 的 `search_cases`、`search_baselines` 支持 `limit`、`offset` 并返回 `has_more`；HTTP 的 Case 和 Pattern 列表同样支持分页，Web 会读取全部页。

模式状态 `needs_recompute` 表示待重新计算，`disputed` 表示有争议或无法唯一确定后继。旧数据库中的 `disputed` 曾同时表示两种情况，需重新发现或人工检查，无法可靠自动区分。

## 当前限制

- 真实验证覆盖一篇文章的 v2/v3 抽取、组装、证据追溯、一次 Web 主体修正及模式候选发现；尚未验收多样本语义质量与真实数据自动晋级。该文档来源分组仍未确认。
- 演示发现会处理数据库中的全部 Case，而演示向量仅识别内置资料。混有真实 Case 时可能失败且演示资料可能已写入；建议启动演示后端时用 `BASELINE_DB_PATH=data/demo.sqlite3` 指定独立数据库。
- Web 暂不支持文件或 CSV 上传；CSV 导入仅有 Python 函数。当前检索为字符串匹配，语义检索尚未实现。
- 案例级合并、拆分目前仅提供 API，尚无前端操作界面；仅支持同主体、草稿证据完整且无既有 Pattern 关联或 Case 反馈的情况。跨主体、已有模式关联、共享证据、重复结构调整等会明确拒绝，不会自动迁移复杂关联。
- 人工上游修正在重抽后先重放，再用于主体解析与 Case 组装；重抽产生新 Claim ID 时按原文锚点匹配反馈。如果无法唯一匹配原陈述，系统会报错并要求人工处理。当前重放尚不是批量事务。
- 本地示例文档和数据库不会加入 Git。演示结果只用于检查产品流程，不代表真实业务判断。
