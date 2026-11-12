# Baseline Web

独立 React + TypeScript 客户端，通过 HTTP API 获取全部业务数据。开发环境的 Vite 代理把 `/api` 请求转发至 `http://localhost:8000`；请先启动后端，再运行：

```bash
npm --prefix web install
npm --prefix web run dev
npm --prefix web run build
```

Fixture 是演示模式，并非真实模型抽取；Live 模式需要后端配置模型。设置 `BASELINE_API_TARGET` 可在开发时覆盖代理地址。页面支持正文和公开 URL 导入，演示按钮调用 `/api/demo`。使用普通 CSS 和系统本地字体，避免运行时外部资源依赖。
