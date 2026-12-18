# PoC-B：计划版本与局部替换

- 状态：已完成（本地机制与并发/故障注入实验；两轮对照：Round 1 暴露 2 项缺陷 → 修复 → Round 2 全通过；人工操作负担对比未招募受试者）
- 日期：2026-12-14
- 代码基线：`dietlens_mvp`（M2/M3 逐餐生效映射基线及本轮 PoC 修复）
- 关联需求、风险和 ADR：作业二 #3、FR-017/018、R-01、R-09
- 原始证据：[round1_baseline_results.json](evidence/round1_baseline_results.json)、[round2_after_fix_results.json](evidence/round2_after_fix_results.json)

## 设计问题与假设

- **问题**：逐餐生效引用（`ActiveMealSlotRef`）与局部替换规则在重叠计划、并发激活、同键冲突、过敏变更和故障中断下，能否始终保证同一餐次仅有一个生效计划、保留历史来源可追溯性且不产生写入分裂？
- **假设**：
  1. 局部替换应仅关闭被替换槽位的旧 `effective_to`，未冲突槽位继续保留原计划；历史实际餐食记录仍可追溯原 `plan_id`/`plan_item_id`；受影响旧采购清单标为 `stale`。
  2. 两个草稿并发确认同一空闲餐位时，仅一个成功，另一个明确返回 `plan_replacement_required`。
  3. 同一 `operation_key` 使用不同 `slot_decisions` 重复提交时必须返回 `operation_conflict`；API 确认路径发生故障时，计划状态与任务状态必须同回滚。

## 备选方案

- **方案 1（原有基线）**：`planning.confirm` 命中回执直接返回旧计划不核对 `slot_decisions`；`api_server.py:plan_confirm` 先提交计划再独立调用 `harness.plan_confirmed`。
- **方案 2（精化后方案）**：`planning.confirm` 回执核对 `plan_id` 与 `slot_decisions` 一致性；在 `Harness` 新增 `confirm_plan_atomic` / `cancel_plan_atomic`，将计划确认、生效槽位更新、旧清单失效、任务状态迁移与回执合并进同库单事务。

## 环境与输入

- 环境：Windows 11 / Python 3.13.9 / 临时隔离 SQLite WAL 数据库（含迁移 `007_active_meals_inventory_batches.sql`）。
- 场景输入：跨日重叠计划、备选计划延迟激活、2 线程并发确认同一槽位、同键异决策重试、档案过敏更新联动、API 层计划确认后注入任务失败异常。

## 方法与复现步骤

```powershell
cd D:\DietLens\dietlens_mvp
$env:PYTHONUTF8 = "1"
python tests\run_pocs.py round2_after_fix
python -m pytest tests\test_poc_refinements.py tests\test_planning_m2_m3.py -q
```

## 指标与判断标准

- 同一 `(meal_date, meal_slot)` 当前生效引用数恒 ≤ 1。
- 历史餐食记录的原计划引用完整保留率 = 100%。
- 并发竞争下 1 成功 / 1 报 `plan_replacement_required`；同键异决策报 `operation_conflict`。
- 故障注入后计划状态与任务状态分裂数 = 0。

## 实际结果

| 检查项 | Round 1 基线结果 | Round 2 修复后结果 |
| --- | --- | --- |
| 局部替换唯一性、旧清单失效与历史来源保留 | **PASS**（生效槽位无重复，旧清单 `stale`，历史记录保留原 `plan_id`） | **PASS** |
| 备选计划保存不生效、显式激活后替换 | **PASS** | **PASS** |
| 双线程并发确认同一空餐位 | **PASS**（1 `ok`，1 `plan_replacement_required`，生效引用=1） | **PASS** |
| 过敏变更将未来生效槽位标为 `needs_recheck` 且差额置未知 | **PASS**（全部未来槽位标 `needs_recheck`，跨计划差额 `unknown`） | **PASS** |
| 同 `operation_key` 不同 `slot_decisions` 冲突检测 | **FAIL**（未报冲突，静默返回旧回执） | **PASS**（明确抛出 `operation_conflict`） |
| API 计划确认故障注入零写入分裂 | **FAIL**（分裂：计划已 `confirmed`，任务仍 `created`） | **PASS**（同回滚：计划 `draft`，任务 `created`） |

## 结果分析与设计影响

1. **实证发现**：M2/M3 设计的逐餐生效映射与并发锁机制在核心冲突场景下表现稳健，但 PoC 暴露了两个工程边界缺陷——幂等回执未校验 `slot_decisions` 载荷差异，以及 API 层计划确认与 Harness 任务关闭分属两次事务导致故障分裂。
2. **设计影响**：确立“计划确认与任务状态同库原子提交”边界（`Harness.confirm_plan_atomic`）及“幂等回执必须核对业务决策载荷”规则，并补齐双存储回归测试。
3. **范围边界**：本实验验证了状态一致性与并发/故障边界；补充研究“局部替换 vs 先关闭旧计划的用户操作负担对比”需要真人受试者实测，本轮未开展并如实保留。

## 后续事项

- 在浏览器中实操复核计划冲突替换界面流程；托管 Postgres 上线前复验迁移 `007` 与并发事务。
