# PoC-C：复合任务与故障恢复

- 状态：已完成（本地故障注入、幂等/并发与越权/清理实验；两轮对照：Round 1 暴露 2 项缺陷 + 1 项并发隐患 → 修复 → Round 2 全通过）
- 日期：2026-12-14
- 代码基线：`dietlens_mvp`（2026-12-13 基线及本轮 PoC 修复）
- 关联需求、风险和 ADR：作业二 #9、#10、FR-010/020、NFR-011/012/015/018、R-12、R-13
- 原始证据：[round1_baseline_results.json](evidence/round1_baseline_results.json)、[round2_after_fix_results.json](evidence/round2_after_fix_results.json)

## 设计问题与假设

- **问题**：当模型超时/输出非法 JSON、客户端重复提交、响应丢失重试、草稿被篡改、多用户并发执行或用户请求删除数据时，Harness 与 API 层能否保证零重复写入、零写入分裂、零跨用户泄露且彻底清理派生回执？
- **假设**：
  1. 模型异常时必须零业务写入、在事件流中记录 `manual_fallback` 及错误码，且用户可通过确定性手动路径继续完成任务。
  2. 快速记餐确认在故障注入时必须原子回滚，响应丢失后的同键重试必须返回同一条餐食记录而非报错。
  3. 100 次同键提交仅写 1 条，10 线程同版本并发修改仅 1 次成功，40 个越权 API 负例零泄露，用户删除连带清理全部关联操作回执。

## 备选方案

- **方案 1（原有基线）**：`api_server.py:quick_log_confirm` 先调用 `meal_records.confirm` 再单独调用 `harness.quick_log_confirmed`；`Harness._invoke` 使用可变实例字段 `_active_user`/`_active_task`；`delete_user_data` 仅清理 `profile:`/`start:` 前缀回执。
- **方案 2（精化后方案）**：新增 `Harness.confirm_quick_log_atomic` 实现记录/任务/事件/回执单事务提交与统一幂等重放；用 `contextvars.ContextVar` 封装不可变 `InvocationContext` 替换实例可变属性；`delete_user_data` 按用户全部 `task_id`/`plan_id`/`record_id` 级联清理 `operations` 回执。

## 环境与输入

- 环境：Windows 11 / Python 3.13.9 / 临时隔离 SQLite WAL 数据库 + 故障注入 Provider（坏 JSON、超时）。
- 场景输入：模型坏 JSON 与超时降级、快速记餐草稿篡改、业务写入与任务确认间故障注入、模拟响应丢失重试、100x 同键提交、10 线程版本并发、6 线程双用户 18 次交错调用、40 个跨用户/缺 Token 越权负例、全量删除后回执核查。

## 方法与复现步骤

```powershell
cd D:\DietLens\dietlens_mvp
$env:PYTHONUTF8 = "1"
python tests\run_pocs.py round2_after_fix
python -m pytest tests\test_poc_refinements.py -q
```

## 指标与判断标准

- 模型故障后非预期业务写入数 = 0，手动继续成功率 = 100%。
- 快速记餐故障注入写入分裂数 = 0，响应丢失重试幂等率 = 100%。
- 100x 同键提交生成唯一记录数 = 1；10 路同版本并发成功数 = 1、冲突数 = 9。
- 40 个越权负例拦截数 = 40/40（0 泄露）；删除后旧回顾/记录回执残留数 = 0。

## 实际结果

| 检查项 | Round 1 基线结果 | Round 2 修复后结果 |
| --- | --- | --- |
| 模型坏 JSON / 超时降级零写入与手动恢复 | **PASS**（均记 `manual_fallback`，手动完成采纳与反馈） | **PASS** |
| 快速记餐篡改拦截、故障零分裂与丢响应重试 | **FAIL**（故障后产生分裂：记录=1 但任务仍 `created`，重试报 `version_conflict`） | **PASS**（篡改拦截，故障零分裂，丢响应重试幂等返回同记录） |
| 100x 同键幂等与 10 路并发版本控制 | **PASS**（100x=1 条，10 路=1 成功 / 9 `version_conflict`） | **PASS** |
| 6 线程双用户 Harness 并发隔离 | **PASS**（SQLite 单锁下 0 串扰，但代码审查检出可变实例字段隐患） | **PASS**（升级 `ContextVar` 不可变上下文，并发彻底隔离） |
| 40 个越权 API 负例拦截（#10） | **PASS**（40/40 返回 401/403，0 泄露） | **PASS** |
| 删除用户清理主数据及全部关联回执 | **FAIL**（回顾回执与餐食记录回执均残留） | **PASS**（全部关联回执清理，其他用户数据不受影响） |

## 结果分析与设计影响

1. **实证发现**：快速记餐确认是典型的“业务服务写 + Harness 任务收尾”复合写路径，一旦两步不在同一事务中，不仅故障会分裂状态，客户端丢失响应后的重试还会直接撞上 `version_conflict` 导致无法自愈；此外，删除路径遗漏了按 `task_id`/`record_id` 存储的操作回执，使已删回顾结果仍留在 `operations` 表中。
2. **设计影响**：将复合写路径收拢到 `Harness` 原子事务协调器，将请求主体从可变实例字段迁移至 `ContextVar`，并把用户删除边界扩展到所有关联回执。
3. **范围边界**：40 个越权负例使用注入的模拟 `authenticator` 验证 API 鉴权逻辑，不替代 Supabase Auth 真实线上 JWT 验证；前端模型降级与恢复交互需在浏览器中另行实操复核。

## 后续事项

- 在浏览器中实操复核快速记餐确认、模型降级提示和过敏补充后的任务恢复交互。
