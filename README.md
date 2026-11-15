# Baseline 证据研究台

将文章中的陈述整理为可追溯的案例和模式，并保留人工审核记录。前端通过 HTTP API 访问数据；CLI、HTTP 和 MCP 使用同一套后端服务和 SQLite 数据。

## 当前界面与已保存结果

Web 以文档、Claim、Case 和 Pattern / Baseline 平级展示，每行一个对象。选中对象后，关联 Case、Claim 和原文可同时保留；文档处理后直接显示产物与未形成 Case 的原因。Claim 可修正解析主体并保留原文称呼，来源确认和模式成员反馈放在对应对象中。

现役入口：<http://127.0.0.1:15174/?view=documents>；API 为 `127.0.0.1:18001`，使用 `data/core-chain.sqlite3`。2026-11-16 核对结果：

| 对象 | 已保存状态 |
|---|---|
| 文档 | 19 篇真实资料，1 篇已处理、18 篇待处理，0 篇演示资料 |
| Claim / Case | 27 条有效 Claim、4 份草稿、4 个当前 Case |
| Pattern / Baseline | 4 个候选 Pattern、0 个 active Baseline |

19 篇正文与 `data/sample/` 文件逐一匹配。文件夹不会被自动扫描，放入文件后仍须导入。已处理的吴恩达文章使用 v3 提示词抽取，并保留一次主体修正及原文证据；另外 18 篇仅完成导入。启动或刷新服务只读取已有结果，点击处理才调用模型。

重启现役入口，在两个终端分别运行：

```bash
BASELINE_DB_PATH=data/core-chain.sqlite3 uv run --env-file .env --extra discovery baseline serve-api --port 18001
```

```bash
VITE_API_URL=http://127.0.0.1:18001 npm --prefix web run dev -- --host 127.0.0.1 --port 15174
```

批量抽取和全库发现分别执行；前一命令会把待处理正文发送至已配置的模型服务：

```bash
BASELINE_DB_PATH=data/core-chain.sqlite3 uv run --env-file .env baseline process --pending --mode live
BASELINE_DB_PATH=data/core-chain.sqlite3 uv run --env-file .env --extra discovery baseline discover --mode live
```

当前候选已使用多语嵌入与真实模型复核，但均未达到独立主体、来源门槛；真实多文档 Baseline 晋级尚未验收。Web 仅使用真实模型，Fixture 保留用于隔离自动化回归。导入备份、退役演示库与本轮核对见[当前交接](docs/handoffs/2026-11-16-live-only-web.md)；[导入记录](docs/handoffs/2026-11-16-local-samples.md)保留查重与原文校验结果。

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

MCP 的 `search_cases`、`search_baselines` 支持 `limit`、`offset` 并返回 `has_more`；HTTP 的 Case 和 Pattern 列表同样支持分页，Web 会读取全部页。

模式状态 `needs_recompute` 表示待重新计算，`disputed` 表示有争议或无法唯一确定后继。旧数据库中的 `disputed` 曾同时表示两种情况，需重新发现或人工检查，无法可靠自动区分。

## 当前限制

- 真实验证覆盖一篇文章的 v2/v3 抽取、组装、证据追溯、一次 Web 主体修正及模式候选发现；尚未验收多样本语义质量与真实数据自动晋级。该文档来源分组仍未确认。
- Web 暂不支持文件或 CSV 上传；CSV 导入仅有 Python 函数。当前检索为字符串匹配，语义检索尚未实现。
- 案例级合并、拆分目前仅提供 API，尚无前端操作界面；仅支持同主体、草稿证据完整且无既有 Pattern 关联或 Case 反馈的情况。跨主体、已有模式关联、共享证据、重复结构调整等会明确拒绝，不会自动迁移复杂关联。
- 人工上游修正在重抽后先重放，再用于主体解析与 Case 组装；重抽产生新 Claim ID 时按原文锚点匹配反馈。如果无法唯一匹配原陈述，系统会报错并要求人工处理。当前重放尚不是批量事务。
- CLI 的 `process --pending` 遇到未捕获异常会停止后续文档；已保存产物仍可查看，失败文档可用 `--document-id` 单篇重试。
- 本地文档和数据库不会加入 Git。Fixture 仅用于隔离测试，不作为真实业务结果。
