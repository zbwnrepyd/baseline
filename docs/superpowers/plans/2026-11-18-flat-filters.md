# 状态标签与平铺筛选实施计划

> 已完成的历史计划，结果见[当轮交接](../../handoffs/2026-11-18-flat-filters.md)。其中常驻筛选布局已被[分模块索引](../specs/2026-11-18-module-index-design.md)取代，不再作为待执行任务。

沿用当前工作区，保留上一轮未提交改动。按用户授权自行确定布局，不再重复请求确认。不自动提交或推送。

- [x] 先更新web成句和组件行为测试，以及unmarked查询回归，运行确认旧实现失败。
- [x] 修改view-model/ui/ReaderPage/LibraryPage与相邻样式，所有Claim入口使用状态标签。
- [x] FilterPicker改常驻平铺，文章依据ingested_at分组，保留请求取消和ID恢复。状态标签单选并可取消。
- [x] API和SQLite仅补unmarked查询值，更新CONTRACTS；DTO及存储原始状态不变。
- [x] 运行web test/build及最快后端浏览测试；浏览器验证真实筛选、证据跳转和390px布局。
- [x] 同步README、ARCHITECTURE与HANDOFF，保留运行入口、检查数据库未被本轮改写。
