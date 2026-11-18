# 状态标签与平铺筛选交接

> 本页记录当轮实现和验证。状态标签及 unmarked 查询保留；常驻筛选条与侧边导航已由[分模块索引交接](2026-11-18-module-index.md)所述布局取代。当前入口和能力见[README](../../README.md)。

分支：`codex/retrieval-cleaning`，继续保留上一轮未提交改动，不自动提交/推送。用户要求状态不要混入Claim，并授权自行确定窄面板布局；后续明确不做过度防护、额外确认或反复风险说明。

## 结果

- Claim成句只显示主体、原谓词、对象和时间。发生状态及来源模态放在独立标签，覆盖资料内Claim、未组装草稿、Case证据、Claim详情和主列表；原文引句及原谓词里的“尚未”“计划”等不变。
- 桌面内容顶部的轻量筛选条，仅保留原有一道导航栏；状态直接点标签，每组单选、可取消，跨组AND。主体及来源文章是一直可见的横向搜索/分页列表，选中项不因查询翻页消失。修改条件回第一页，保留地址与返回恢复，不强制滚回页首。
- 文章按上海时区收录日期分组；资料行也显示收录日期。手机筛选条在结果上方；主体和文章横向滚动选择，不是下拉或弹层。清洗预览的类型筛选同样改为标签。
- 未标注表示字段为空，uncertain表示已标记为不确定；新增查询值`event_status=unmarked`仅查null或缺字段，不扩展存储枚举。

## 文件与接口

- `web/src/view-model.mjs`：取消生成状态/模态前缀。
- `web/src/ui.tsx`、`style.css`：共享ClaimTags及标签样式。
- `web/src/library/LibraryPage.tsx`、`FilterPicker.tsx`、`library.css`：常驻面板、平铺状态、文章日期分组和选项查询。
- `web/src/reader/ReaderPage.tsx`、`reader.css`：各关联Claim使用标签，预览类型用标签。
- `web/src/main.tsx`：标签选择保留滚动位置。
- `src/baseline/api/server.py`、`store/sqlite.py`：只新增unmarked查询分支。
- `web/tests/{filters,library-regression,reader-regression,view-model}.test.mjs`、`tests/unit/test_browse.py`：相邻回归。
- README、CONTRACTS、BASELINE_SPEC、ARCHITECTURE与设计/计划同步当前行为。

## 验证与运行

`uv run pytest -q` 176通过；`uv run ruff check .`通过；`npm --prefix web test` 53通过；`npm --prefix web run build`及`git diff --check`通过。

真实页面1280px与390px均无横向溢出，筛选面板select数量为0。未标注筛选返回117条，标题无状态前缀、标签单独可见。状态标签、文章搜索、分页、清除及地址恢复保留已有接口语义。未进行模型调用或资料重算。

现役入口仍是 <http://127.0.0.1:15176/>，API18003已重启加载查询值。数据仍为20篇已处理、782 Claim、191 Case、17待审、9反馈；候选0、活动Baseline0、历史归档5。启动命令同README。

采用[Carbon平铺多类别筛选](https://v10.carbondesignsystem.com/patterns/filtering/)与[NN/G筛选连续性](https://www.nngroup.com/articles/applying-filters/)作为交互依据；沿用项目现有视觉与查询能力，不引入额外搜索框架。没有添加分面数量、日期范围查询或新的批量加载逻辑。

最终布局按用户后续要求调整为内容顶部筛选条，浏览器核对只有一道aside导航。桌面1280px筛选条高219px；手机390px横向内容宽度仍390px。最终截图和浏览器日志保存在 `/Users/calmfish/.local/share/baseline/reports/flat-filters-2026-11-18/`。前端预览已重新启动，15176与API18003可用。
