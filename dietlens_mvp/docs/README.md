# DietLens 文档入口

本目录为 DietLens 开发、设计修订、验证和作业三交付提供共享记录。正式需求和作业提交材料仍保存在旧仓库；代码实现以本仓库为准。两者发生差异时，分别记录需求/设计基线与实现现状，不自动以代码覆盖正式设计。

## 目录职责

| 位置 | 权威内容 |
| --- | --- |
| [baseline/](baseline/README.md) | 正式 SRS、作业二设计报告、作业三要求的来源与用途 |
| [design/](design/architecture.md) | 当前有效设计描述、领域模型、设计变化和 ADR |
| [development/](development/status.md) | 实现状态、路线图、重要迭代记录和风险 |
| [evaluation/](evaluation/README.md) | 11 项作业二验证问题的分类、重点 PoC 计划与工程验证证据 |
| [submission/](submission/assignment-3.md) | 作业三九项成果及展示/提交要求的追踪入口 |

## 推荐阅读顺序

1. [正式基线](baseline/README.md)
2. [当前实现状态](development/status.md)
   当前 M0–M4 任务见 [开发与验证待办](development/todo.md)。
3. [架构](design/architecture.md)与[领域模型](design/domain-model.md)
4. [评估与验证总览](evaluation/README.md)（含 [11 项验证问题及 PoC 分类](evaluation/poc/README.md)）
5. [作业三交付追踪](submission/assignment-3.md)

## 信息权威性

- SRS 是产品需求基线，见 [基线索引](baseline/README.md)。
- 作业二正式提交是初始设计基线；后续已经验证并决定的改变以设计文档和 Accepted ADR 记录。
- 作业三官方要求决定当前阶段交付范围。
- 本仓库源码、配置和测试反映实现现状；代码存在不等于行为已验证，也不等于设计已获团队认可。
- 旧仓库的中间稿、过程记录和未确认方案仅作历史材料，不作为当前决策依据。

## 维护规则

同一事实只在其权威文档中维护，其他文档使用链接或 ADR 编号引用。重要设计选择建立 ADR；相对作业二设计基线的实质变化更新 [设计变更记录](design/changelog.md)；开展 PoC、完成迭代、获得测试结果或风险状态改变时，仅更新受影响的文档。没有执行的测试和实验不得标为通过。

| 实际事件 | 更新位置 |
| --- | --- |
| 重要设计决策 | `design/decisions/` |
| 相对作业二的实质设计变化 | `design/changelog.md` |
| 架构或领域模型变化 | `design/architecture.md` 或 `design/domain-model.md` |
| 开展 PoC | `evaluation/poc/` 中的记录及关联 ADR |
| 完成开发迭代 | `development/worklog.md`、`development/status.md` |
| 获得新验证结果 | `evaluation/validation/` |
| 发现或解决重要风险 | `development/risks.md` |
| 团队确认计划或范围 | `development/roadmap.md` |
| 形成作业三证据 | `submission/assignment-3.md` |

## 动态维护约定

本项目采用“边开发、边形成作业三证据”的工作方式。Agent 每次完成有明确目标的开发任务后，都要先判断本次工作是否改变了实现状态、设计、验证证据、风险或作业三交付状态，再更新受影响文档。文档更新属于任务完成的一部分，不要求每次普通代码修改都改动全部文档。

建议按以下顺序记录一次迭代：

1. 在 `development/worklog.md` 记录任务目标、实际结果、使用的工具、人工审查和证据。
2. 在 `development/status.md` 记录实现范围；测试、构建或回归结果写入 `evaluation/validation/`。
3. 若改变设计，先用 ADR 记录状态和理由，再更新 `design/architecture.md`、`design/domain-model.md` 或 `design/changelog.md`。
4. 若验证了设计假设，在 `evaluation/poc/` 记录方法、结果、限制和设计影响。
5. 更新 `development/risks.md`、`development/roadmap.md` 和 `submission/assignment-3.md` 中受影响的状态或证据入口。

每次记录都应区分代码静态存在、实际执行结果、历史结果和团队尚未确认的内容。Agent 不得补写没有发生的实验、测试、成员贡献、AI 使用或成本数据。任务结束时应检查相对链接，并在进度汇报中说明文档同步情况。
