# 设计变更记录

本页只记录相对于作业二正式提交设计基线的实质性设计变化。普通代码修改、仓库目录调整、兼容入口和未实施候选方案不作为已完成的设计变更。

截至 2026-12-11，尚无经团队确认并有验证状态记录的作业三设计变更。作业二中预先提出的 Part III 验证安排仍是待验证问题，不构成已完成变更。

## 记录格式

每项变化记录：日期、原设计、更新后的设计、变更原因、关联 ADR、验证状态及证据位置。状态应区分提议、已接受但未验证、已验证和撤回/替代；只有有实际证据的结论才能标记为已验证。

| 日期 | 原设计 | 新设计 | 原因 | ADR | 验证状态与证据 |
| --- | --- | --- | --- | --- | --- |
| 2026-12-15 | 以单次微行动任务协调选餐、确认和反馈 | 自由对话按意图选择介入程度；普通选餐不创建行动；按已确认反馈调整排序，站内提醒单独判断时机 | 减少无关追问和用餐前催反馈，区分排队、临时聚餐和稳定偏好 | 未新增 ADR | [本地实现与验证范围](../evaluation/validation/2026-12-15-desktop-redesign.md)，多日部分使用模拟时间 |
| 2026-12-15 | 把选餐与实际进食写成同一餐次操作 | 用户表达的选择可在 24 小时内补记；确认后才创建实际进食记录，可更正为另一餐或关闭 | 保留跨对话的后续入口，同时让实际记录继续由用户确认 | 未新增 ADR | [本地实现与验证范围](../evaluation/validation/2026-12-15-desktop-redesign.md)，隔离合成账号浏览器流程已验证 |
| 2026-12-15 | 首次进入先收集目标、预算和手写饮食边界，未建档时阻断部分餐次操作 | 先用可跳过的选择题建立菜系、口味、用餐方式和建议方式，最后才问过敏/忌口；预算和当前口味属于单次餐次上下文；偏好可在设置逐项修改 | 修正首次体验顺序，支持用户在真实餐次中逐步补充上下文 | 待归档 | **已验证（桌面）**：`280 passed`、Web build、首次引导与餐次流程浏览器回归；移动端完整交互待验证 |
| 2026-12-14 | 微行动 `tools.py:filter_options` 仅做餐名子串过滤，且未校验 `generate_actions` 新增食物文案 | 复用 `food.py` 中英文术语归一 `_terms`/`_contains_term`，并新增 `_addon_conflicts` 规避命中硬约束的新增动作维度 | PoC-A Round 1 发现花生过敏会放行英文 `"Peanut salad"`，且水果过敏仍生成“加一份蔬菜或水果” | 待归档（关联 PoC-A） | **已验证**（PoC-A Round 2 `4/4 PASS`，`tests/test_poc_refinements.py`） |
| 2026-12-14 | `planning.confirm` 命中回执直接返回不校验 `slot_decisions`；`api_server.py` 计划确认与快速记餐将业务写入和 Harness 任务更新拆为两次事务 | 回执校验 `plan_id` 与 `slot_decisions` 冲突；在 `Harness` 增加 `confirm_plan_atomic` / `cancel_plan_atomic` / `confirm_quick_log_atomic` 同库单事务提交并支持丢响应幂等重放 | PoC-B 与 PoC-C Round 1 故障注入暴露写入分裂，且快速记餐重试触发 `version_conflict` | 待归档（关联 PoC-B/C） | **已验证**（PoC-B `6/6 PASS`、PoC-C `6/6 PASS`，`263 passed`） |
| 2026-12-14 | `Harness._invoke` 通过可变实例字段 `_active_user`/`_active_task` 传递当前主体 | 改用 `contextvars.ContextVar` 封装每请求不可变 `InvocationContext`（`current_user()`/`current_task()`） | 消除多线程并发下跨用户上下文覆盖风险 | 待归档（关联 PoC-C） | **已验证**（PoC-C 6 线程双用户隔离 + `test_poc_refinements.py`） |
| 2026-12-14 | `store.py:delete_user_data` 仅按 `profile:`/`start:` 前缀清理 `operations` 表回执 | 删除前收集用户全部 `task_id`/`plan_id`/`record_id`，级联清理所有关联操作回执 | PoC-C Round 1 发现删除用户后回顾回执和餐食记录回执仍残留在 `operations` 表 | 待归档（关联 PoC-C） | **已验证**（PoC-C Round 2 + `test_poc_refinements.py`） |
| 2026-12-14 | 微行动反馈窗口在 M4 仅作为临时实现参数（24h），进行中窗口前端原示“暂无反馈” | 正式固定 `FEEDBACK_WINDOW = 24 hours` 滚动窗口，区分 `performed_at` 归周北极星与 24h 冻结覆盖率，并在窗口进行中明确展示“窗口进行中”提示 | 兼顾晚餐次日补填与周回顾及时性，消除用户理解歧义 | [ADR-001](decisions/ADR-001-feedback-window-24h.md)（Accepted） | **已验证**（[PoC-04](../evaluation/poc/PoC-04.md) `5/5 PASS` + 浏览器实测通过，关闭 R-11） |
