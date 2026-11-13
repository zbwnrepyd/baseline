# Baseline 证据研究台

将文章中的陈述整理为可追溯的案例和模式，并保留人工审核记录。前端与后端通过 HTTP API 分离；CLI 与只读 MCP 使用同一套后端服务和 SQLite 数据。

## 本地运行

需要 Python 3.12、[uv](https://docs.astral.sh/uv/) 和 Node.js（20.19+ 或 22.12+）。以下命令分别在项目根目录的两个终端运行：

```bash
uv sync
uv run baseline init
uv run baseline serve-api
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
uv run --env-file .env --extra discovery baseline serve-api
```

## 命令与接口

- `uv run baseline process --pending --mode live`：处理待处理文档。也可指定 `--document-id`。
- `uv run baseline discover --mode live`：对已有案例发现模式；`fixture` 仅适用于演示数据。
- `uv run baseline serve-mcp`：启动标准输入输出 MCP 服务，提供模式、案例和来源证据的只读查询。
- 本地 API 文档：启动后访问 `http://127.0.0.1:8000/docs`。
- 检查：`uv run pytest -q`、`uv run ruff check .`、`npm run build --prefix web`。

人工标记排除、重新纳入、反例、重命名，以及模式级合并/拆分等决定会保存并在重新发现时重放。案例级结构操作可用 `GET /api/cases/{id}/drafts` 查看草稿，向 `POST /api/feedback` 提交：合并以保留 Case 为 target，使用 `operation=merge_cases` 与 `payload={"case_id":"被合并 Case 的 ID"}`；拆分使用 `operation=split_case` 与 `payload={"draft_ids":["迁出草稿 ID"]}`。来源分组须经过人工确认；未知来源不会自动算作独立信源。当前界面没有来源分组编辑入口，可用 `POST /api/feedback` 提交 `{"target_type":"document","target_id":"文档 ID","operation":"set_origin_group","payload":{"origin_group_id":"人工确认的原始来源 ID"}}`，然后重新运行发现；同一原始来源应使用相同 ID。陈述有来源不代表内容已证实，模式晋级也不证明效果或因果关系。

## 当前限制

- 2026-11-13 使用 `deepseek-flash` 和 v2 提示词完成一篇 3,377 字真实样本的隔离测试：一次模型请求得到 64 条 Claim、5 个 Case，64 条引句定位和证据 API 查询全部通过。这验证结构与追溯链路，尚未人工验收语义质量、多样本稳定性、真实模式发现或自动晋级。
- 演示发现会处理数据库中的全部 Case，而演示向量仅识别内置资料。混有真实 Case 时可能失败且演示资料可能已写入；建议启动演示后端时用 `BASELINE_DB_PATH=data/demo.sqlite3` 指定独立数据库。
- Web 暂不支持文件或 CSV 上传；CSV 导入仅有 Python 函数。当前检索为字符串匹配，语义检索尚未实现。
- 案例级合并、拆分目前仅提供 API，尚无前端操作界面；仅支持同主体、草稿证据完整且无既有 Pattern 关联或 Case 反馈的情况。跨主体、已有模式关联、共享证据、重复结构调整等会明确拒绝，不会自动迁移复杂关联。
- 人工上游修正会在重抽与主体解析后重放；如果无法唯一匹配原陈述，系统会报错并要求人工处理。当前重放尚不是批量事务。
- 本地示例文档和数据库不会加入 Git。演示结果只用于检查产品流程，不代表真实业务判断。
