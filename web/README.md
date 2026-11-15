# Baseline Web

独立 React + TypeScript 客户端，通过 HTTP API 获取全部业务数据。开发环境的 Vite 代理把 `/api` 请求转发至 `http://localhost:8000`；请先启动后端，再在项目根目录运行：

```bash
npm ci --prefix web
VITE_API_URL=http://127.0.0.1:8000 npm --prefix web run dev
npm --prefix web run build
```

开发代理优先使用 `VITE_API_URL`，其次使用 `BASELINE_API_TARGET`，均未设置时使用上述默认地址。已保存真实样本的启动命令、查看地址和导航见[项目 README](../README.md)。

页面支持正文和公开 URL 导入；处理和模式发现固定使用真实模型，需要后端配置模型。Web 不提供演示加载或运行模式切换；历史记录仍按保存的抽取方式标注来源。使用普通 CSS 和系统本地字体，避免运行时外部资源依赖。
