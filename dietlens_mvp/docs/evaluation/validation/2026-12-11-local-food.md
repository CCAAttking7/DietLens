# 2026-12-11 本地首轮开发验证

## 环境

- Python 3.13.5，pytest 9.2.0，FastAPI 0.162.0，uvicorn 0.54.0。
- Node.js 24.11.1，npm 11.6.2；Web 依赖按 `web/package-lock.json` 安装。
- Windows PowerShell；Python 启用 UTF-8 模式。代码来自当前工作区提交 `834b9cc` 加本轮未提交修改。

## 执行步骤与结果

| 步骤 | 命令/操作 | 结果 |
| --- | --- | --- |
| Web 依赖安装 | `npm ci --no-audit --no-fund --prefix web` | 成功，安装 78 个依赖包；没有写入 package manifest 变更 |
| Python 全量测试 | `PYTHONUTF8=1`、`PYTHONIOENCODING=utf-8`、`PYTHONPATH=backend`；`python -m pytest -q` | `232 passed in 35.92s` |
| Web 生产构建 | `npm run build --prefix web` | TypeScript 检查及 Vite 构建成功 |
| 本地 API 启动 | SQLite、demo auth、数据库路径 `data/local_demo.db`；Uvicorn 监听 `127.0.0.1:8000` | 服务启动成功；`/api/status` 返回 HTTP 200 |
| 无档案食品搜索 | `GET /api/foods/search?user_id=web-demo-user&q=燕麦` | HTTP 200；返回 1 条 FoodData Central 本地样例，`personalized=false`、`failures={}` |
| 其他食品样例 | 分别查询鸡蛋和豆腐 | 各返回对应本地条目；不依赖网络来源 |
| 首次数据库目录创建 | 指定不存在的 `data/local_demo.db` 启动 API | SQLite 自动创建父目录和数据库文件 |
| 浏览器页面检查 | Chrome headless 打开 `http://127.0.0.1:5173/#food` 并截图 | 无档案时可进入食品核对页；页面显示独立查询说明、常见食品入口及来源信息 |

## 结果解释与限制

- 本次新增的“无档案独立食品浏览”“默认离线数据源”和“SQLite 自动建库”回归测试均通过；全量测试 `232 passed`。
- `food_catalog.json` 目前只有 4 条营养样例，足以验证本地检索和来源展示，不代表覆盖日常饮食或品牌食品。
- 首轮检查只观察了首次页面渲染；后续已通过 Chrome DevTools Protocol 点击“燕麦”并完成食品页到 API 的验证，详见下方 2026-12-12 记录。
- 首次验证时尚未执行持久性流程；追加验证已覆盖 SQLiteStore 关闭后由新实例读回，Uvicorn 整体服务重启后的 API 读回仍待验证。
- 在线食品来源、Postgres/Supabase、认证隔离、压力、无障碍和用户研究尚未验证。
- 全量 pytest 结果来自本机已有 Python 3.13.5 环境；本轮 SQLite 读回使用新仓库 `.venv`。干净机器仍需按根 README 安装依赖。

## 追加验证：前端修复与 SQLite 读回

- 前端：修复 `web/src/App.tsx` 中工具面板 JSX 条件分支的闭合问题后，重新执行 `npm run build`，TypeScript 检查及 Vite 生产构建均成功。
- SQLite：使用现有 `SQLiteStore` 将测试档案写入 `.pytest_cache/local-persistence-check.sqlite3`，关闭连接，再创建新的 `SQLiteStore` 并读回。用户 ID、过敏信息和版本号均与写入值一致。该检查验证存储层跨连接持久化；尚未验证重启 Uvicorn 服务后的 API 读回。
- API：本地 `/api/status` 返回 200；食品搜索 API 返回一条 USDA 燕麦样例，`personalized=false`，且无外部来源失败。
- 浏览器：原生桌面自动化管道连接失败后，改用 Chrome DevTools Protocol 控制无头浏览器。无档案访问 `/#food`，点击“燕麦”快捷查询，页面显示 1 条“燕麦片（干）” USDA 结果；Uvicorn 日志确认 `/api/foods/search` 返回 HTTP 200。页面保留左侧导航，结果以“来源资料”呈现，未显示个性化安全结论。截图见 [食品核对页面与查询结果](food-search-local.png)。

## 2026-12-12 浏览器到 API 验证补充

- 自动化方法：Chrome headless + DevTools Protocol；浏览器桌面自动化管道不可用时采用此方式，不安装项目依赖。
- 页面操作：访问 `http://127.0.0.1:5173/#food`，确认无档案可直接进入，点击常见食品“燕麦”。
- 页面结果：显示 1 条 USDA FoodData Central 资料“燕麦片（干）”，明确标记“来源资料”和个性化判断边界。
- API 证据：Uvicorn 请求日志确认 `/api/foods/search?user_id=web-demo-user&q=燕麦` 返回 HTTP 200。
- 视觉结果：[食品核对页面与查询结果](food-search-local.png)。截图覆盖左侧主导航和搜索结果卡片。
- 范围：验证了食品核对这一条浏览器到 API 路径；计划、库存、餐食记录等页面流程仍待回归。
