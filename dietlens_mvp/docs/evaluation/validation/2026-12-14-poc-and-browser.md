# 2026-12-14 PoC-A/B/C 两轮实测、修复回归与本地浏览器复核

- **日期**：2026-12-14
- **环境**：Windows 11 / Python 3.13.9 / Node v24.16.0 / npm 12.2.0；本地 SQLite WAL 隔离库（`online=False`，无云端或付费模型调用）
- **验证脚本与原始数据**：
  - PoC 脚本：`tests/run_pocs.py`
  - Round 1 基线原始数据：`docs/evaluation/poc/evidence/round1_baseline_results.json`
  - Round 2 修复后原始数据：`docs/evaluation/poc/evidence/round2_after_fix_results.json`
  - 回归测试：`tests/test_poc_refinements.py`

## 1. PoC-A/B/C 两轮验证对照

| 实验 | Round 1（未改代码基线） | 暴露的真实缺陷 | Round 2（修复后复验） |
| --- | --- | --- | --- |
| **PoC-A** 食品安全边界 | `3/4 FAIL` | `tools.py` 未做中英文过敏词归一（花生过敏放行 `"Peanut salad"`），且 `add_on` 维度未排查新增“蔬菜或水果”与硬约束冲突 | **`4/4 PASS`**（60/60 食品评估 0 错误放行、4 条本地样例不确定性保留、来源冲突与固液隔离、微行动中英文与新增食物安全过滤） |
| **PoC-B** 计划版本与局部替换 | `4/6 FAIL` | ① 同 `operation_key` 传入不同 `slot_decisions` 未抛 `operation_conflict`；② `api_server.py:plan_confirm` 与 `harness.plan_confirmed` 分两次事务，故障注入产生写入分裂 | **`6/6 PASS`**（局部替换唯一性与历史来源完整、备选延迟激活、双线程并发 1 胜出/1 报冲突、过敏更新标 `needs_recheck`、同键异决策拦截、故障注入零分裂） |
| **PoC-C** 复合任务与故障恢复 | `4/6 FAIL` | ① `api_server.py:quick_log_confirm` 两步事务在故障后写入分裂且重试触发 `version_conflict`；② `delete_user_data` 遗漏回顾与餐食记录回执；另查出 Harness 使用可变实例属性 `_active_user`/`_active_task` | **`6/6 PASS`**（模型坏 JSON/超时降级零写入并手动继续、快速记餐原子提交与丢响应幂等、100x 幂等与 10 路并发、6 线程双用户 `ContextVar` 隔离、40 越权负例 40/40 拦截、删除级联清理全部回执） |

## 2. 自动化测试与前端构建

```powershell
cd D:\DietLens\dietlens_mvp
$env:PYTHONUTF8 = "1"
python -m pytest -q
cd web
npm run build
```

- **Python 全量回归**：**`263 passed in 14.56s`**（相对 12-13 基线 `253 passed` 新增 10 项双存储 PoC 回归用例，0 失败）。
- **前端生产构建**：`tsc -b && vite build` 通过（耗时 **878ms**）。

## 3. 本地真实浏览器端到端复核（`http://127.0.0.1:5173`）

使用干净本地 SQLite（`data/poc_browser_check.db`、`DIETLENS_AUTH_MODE=demo`、`DIETLENS_FOOD_ONLINE_SOURCES=false`）启动前后端，在内置浏览器中完成 5 项实操验证，全过程无未预期控制台错误或 5xx 响应：

1. **无档案食品核对（PASS）**：直接访问 `/#food` 点击“燕麦”，返回 USDA 样例“燕麦片（干）”（`173904`），明确展示“配料：待核对”“过敏原：待核对”及未设档案不作个性化判断的提示。
2. **档案与过敏初始化（PASS）**：通过设置向导配置预算 30 元/餐、过敏“花生”并开启历史回顾授权，刷新页面后读回一致（`GET /api/profile/web-demo-user` 返回 `200`）。
3. **微行动过敏过滤与反馈持久化（PASS）**：输入“午餐可选番茄面和花生拌面”，确认后“花生拌面”被排除，仅给出“番茄面”候选；采纳并提交执行日期 `2026-12-14`、备注“浏览器实测完成”的“做到了”反馈，**整页刷新后状态、执行日期和补充说明完整恢复**；回顾页“自述完成的微行动”更新为 `1`。
4. **计划冲突逐餐替换（PASS）**：为 `2026-12-15` 午餐确认“鸡肉饭 150g”后，再为同一餐次预览“牛肉面 180g”并点击确认；页面准确弹出“这些餐次已有安排”冲突区与“保留当前安排 / 替换为新安排”单选，选择替换后确认成功（`200`），生效餐次保持为 `1`。
5. **390×844 移动端防溢出（PASS）**：今天、食品核对、计划、库存四个页面均无页面级横向溢出。

### 浏览器实测检出并当轮修复复验的 5 处 UI/UX 细节（全部 PASS）
首轮浏览器走查检出 5 处局部样式与文案歧义，随即修改 `web/src/App.tsx`、`web/src/components/WorkbenchScreen.tsx` 与 `web/src/styles/assignment2-visual.css`，重新执行 `npm run build`（900ms 通过）并在真实浏览器逐项复核通过：
1. **796px 按钮折行修复（PASS）**：解除 `.quiet-button` 固定 `36px` 宽度，“手动填写这一餐”“修改餐次与选项”均单行正常显示。
2. **反馈选择卡片对比度修复（PASS）**：将 `.meal-flow-card .feedback-choice` 调整为浅色卡片 + 深色主副文字，4 项反馈卡片对比度清晰。
3. **24 小时进行中窗口回顾提示优化（PASS）**：在 `WorkbenchScreen.tsx` 中，当存在已采纳/已完成行动且 24h 窗口尚未结束时，将“已反馈的行动 / 反馈中已完成 / 正在变好的方向”明确显示为“窗口进行中”并附说明文案，不再误示“暂无反馈”。
4. **计划/库存复选框与冲突替换框修复（PASS）**：`label.inventory-unknown` 改为行内水平对齐，`.review-card .meal-row` 冲突框改为全宽卡片布局且禁用态确认按钮对比度清晰。
5. **390×844 移动端顶栏、欢迎卡片与进度条修复（PASS）**：顶栏完整显示“设置”，右上角图标与标题零重叠，4 步进度条以 2×2 网格呈现且无内部或页面级横向滚动条。

### 第三轮浏览器专项复核：2 条异常路径与 40 条扩充离线食品库（全部 PASS）
将 `backend/dietlens_mvp/data/food_catalog.json` 从 4 条经官方 USDA FoodData Central API 核验扩充至 **40 条常见基础食品**，并配置不可达本地模型端口（`DIETLENS_MODEL_BASE_URL=http://127.0.0.1:19999/v1`、`DIETLENS_MODEL_TIMEOUT=2`）在干净数据库上完成 5 项浏览器实操复核（`0` 控制台错误、`0` 5xx 响应）：
1. **无档案查询扩充食品库（PASS）**：`/#food` 明确展示“内置 40 条”及快捷按钮，点击“鸡胸肉”返回“鸡胸肉（去皮去骨，生）”（`171077`，`FoodData Central SR Legacy · 2019-04-01`）。
2. **过敏留空建档（PASS）**：建立目标与 30 元预算档案时保留过敏原留空，确认页显示过敏信息“未提供”。
3. **异常路径 B — 模型连接故障 `manual_fallback` 降级与手动继续（PASS）**：发送“午餐可选鸡肉饭和花生拌面”后，真实 `OpenAICompatibleProvider` 连接被拒，页面无崩溃并清晰显示“自动整理暂时不可用。我保留了你的输入，请检查下面的内容；也可以直接手动填写。”，保留原描述并打开手动核对表单，允许继续确认。
4. **异常路径 A — 过敏未确认停止与补充恢复（PASS）**：确认餐次后任务安全停止并提示“这一餐暂时停在这里 / 生成建议前需要先确认过敏信息”；点击“确认过敏信息”补充“花生”保存后，按钮切换为“过敏信息已补充，继续核对这一餐”；点击后新建任务自动预填“午餐”与“鸡肉饭、花生拌面”并要求人工核对，确认后过滤“花生拌面”、仅展示“鸡肉饭”候选且未自动采纳（关闭 R-03、R-13）。
5. **过敏态下扩充食品库核对（PASS）**：已确认花生过敏后检索“花生”显示 `与条件冲突`（`172430`），检索“鸡胸肉”显示 `需要核对`（`171077`，未误标安全）。

## 4. 仍未覆盖的验证边界
- 托管 Postgres 迁移/读写、真实 Supabase Auth 登录态与公网部署（本轮按安排暂不开展）。
- 在线外部食品源大样本覆盖率、多模态图片标签识别、30 分钟并发压测及 6 名受试者形成性用户研究。
