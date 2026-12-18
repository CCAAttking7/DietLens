# 领域模型

作业二正式设计与当前模型代码需要分别阅读。本页描述代码中可见的核心类型，不裁决后续领域模型应以哪一方覆盖另一方。

## 作业二设计边界

作业二强调分开保存未来计划、当前生效餐次、采购准备、共享库存、实际餐食，以及微行动提案、采纳决定和执行反馈。食品身份与逐字段来源证据分别记录；食品能否浏览、记录或进入主动推荐，按用途和证据判断。Harness 维护交互任务和恢复进度，不拥有业务事实。回顾读取获授权的业务记录，并显示来源和覆盖范围。具体对象定义见正式报告第 2 章及 [基线索引](../baseline/README.md)。

## 当前代码对象

以下类型可在 `backend/dietlens_mvp/models.py` 及相应业务模块中找到。清单表示代码现状，不代表每个类型均已覆盖作业二设计中的完整语义。

| 对象/类型 | 当前代码位置 | 当前职责概述 |
| --- | --- | --- |
| `Profile`, `ProfileDraft` | `models.py`、profile 相关服务 | 用户档案数据及编辑草稿。 |
| `Task`, `Context`, `Action`, `Event` | `models.py`、`harness.py` | Harness 任务协调、动作状态、行动决策时间、反馈窗口及事件追踪信息。反馈历史含执行结果、记录时间和用户自述执行日期。 |
| `Plan`, `PlanItem`, `ActiveMealSlotRef` | `models.py`、`planning.py`、存储迁移 | 计划版本、计划条目及按日期/餐次记录的生效来源历史。冲突必须逐餐选择保留或替换；备选计划确认保存时不生效。 |
| `ShoppingList`, `ShoppingListItem` | `models.py`、`planning.py` | 采购清单、来源计划条目、手工调整、采购/准备状态和库存核对状态。 |
| `InventoryItem` | `models.py`、`planning.py` | 有效期及数量可未知的库存批次；相同食材和单位可以有多个批次。 |
| `MealRecord` | `models.py`、`meal_records.py` | 实际餐食记录。 |
| `FoodObservation`, `FoodRecord` | `models.py`、`food.py` | 食品观察/食品记录及食品相关处理。 |
| `Decision`, `Execution` | `models.py`、微行动相关服务 | 行动决定与执行反馈。 |
| `TaskState`, `CareState` | `models.py`、Harness/状态相关模块 | 任务状态与照护相关状态。 |

当前 `Action` 记录 `decision_at`、`feedback_window_ends_at`、`task_id` 与 `feedback_history`；反馈历史支持 `performed_at`。回顾服务以用户自述执行日期统计去重完成行动，并以反馈窗口截止时间形成周期覆盖统计。24 小时反馈窗口已于 2026-12-14 经 [ADR-001](decisions/ADR-001-feedback-window-24h.md) 正式确认为产品规则。详细实现与验证见 [M4 验证记录](../evaluation/validation/2026-12-12-m4.md) 与 [PoC-04](../evaluation/poc/PoC-04.md)。
## 基线与实现差异的维护方式

本轮已在当前模型中落实逐餐生效引用、库存批次有效期和未知数量、清单差额状态及档案硬约束变更后的未来餐次复核标记。相关回归见[2026-12-12 M2/M3 验证](../evaluation/validation/2026-12-12-m2-m3.md)。作业二的 `PlanVersion`、字段级 `FieldEvidence`、`ContextSnapshot`、`Proposal`、`CandidateDecisionEvent` 和 `Review` 等其余细化概念仍需逐项映射；本轮实现不代表其它模型已等价。
