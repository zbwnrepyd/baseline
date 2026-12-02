# Baseline Web

独立 React + TypeScript 客户端，通过 HTTP API 访问后端。先按[项目 README](../README.md)启动所需数据库的 API，再从项目根目录运行前端。以下以默认 API 端口为例：

```bash
npm ci --prefix web
VITE_API_URL=http://127.0.0.1:8000 npm --prefix web run dev
npm --prefix web test
npm --prefix web run build
```

Vite 的 `/api` 代理优先使用 `VITE_API_URL`，其次使用 `BASELINE_API_TARGET`，默认指向 `http://localhost:8000`。产物继续使用同源 `/api`。

收集页提交文字、公开 URL 或 PDF，由后端查找来源并保存原文。提取和模式发现使用 live 模型。页面使用普通 CSS 和系统本地字体。
