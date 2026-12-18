# 作业三交付追踪

## 2026-12-16 更新

报告新增自由对话、跨餐次补记流程和可核实的 AI 开发与工具反思初稿。原 12 月 14 日数据保留为历史结果，最新环境的测试记录见[本轮验证](../evaluation/validation/2026-12-16-companion.md)。第 6、8 章仍需团队补齐实际使用经历，第 9 章须逐人核对；展示文稿、录屏、真实参与者研究和课堂反馈尚未完成。新版分支及本地修改提交后需要在报告中更新 commit，干净环境运行也需再次验证。

本页依据作业三官方要求建立证据追踪入口，不是最终报告。官方要求文件及交付边界见[正式基线](../baseline/README.md)。状态表示交付准备程度，不代表相关功能是否已实现。

## 九项成果

| # | 官方成果 | 项目证据入口 | 当前状态 | 尚缺成果 | 最后核验 |
| --- | --- | --- | --- | --- | --- |
| 1 | Summary（约 500 词）：构建内容、经验、相对 Part II 的设计演化、当前状态 | [完整报告 第 1 章](../../assignment3/DietLens_Assignment3_Report.md)、`development/status.md`、`design/changelog.md` | **已写入完整报告（初版）** | 展示后融入反馈，按需提供英文版 | 2026-12-14 |
| 2 | Refined Design：更新后的逻辑/部署/技术架构、图、决策及相对 Part II 的变更记录 | [完整报告 第 2 章](../../assignment3/DietLens_Assignment3_Report.md)、[ADR-001](../design/decisions/ADR-001-feedback-window-24h.md)、`design/architecture.md`、`design/changelog.md` | **已写入完整报告**（含架构图、D1–D6 决策、已确认 `ADR-001` 与 7 条变更记录） | 无阻塞缺口（后续随展示反馈按需微调） | 2026-12-14 |
| 3 | Prototype and PoC：代码仓库链接、运行说明、实现覆盖/未覆盖范围，若有则含部署信息 | [完整报告 第 3 章](../../assignment3/DietLens_Assignment3_Report.md)、`README.md`、`tests/run_pocs.py` | **已写入完整报告**（40 条离线 USDA 食品库、`263 passed`、Web 构建 905ms、三轮浏览器复核含 2 条异常路径全通过） | 推送本轮本地代码至远端仓库并在干净环境复验 | 2026-12-14 |
| 4 | PoC Evaluation：设计问题、方法、结果及对最终方案的影响 | [完整报告 第 4 章](../../assignment3/DietLens_Assignment3_Report.md)、[PoC 总表](../evaluation/poc/README.md)（[PoC-A](../evaluation/poc/PoC-A.md)、[PoC-B](../evaluation/poc/PoC-B.md)、[PoC-03](../evaluation/poc/PoC-03.md)、[PoC-04](../evaluation/poc/PoC-04.md)、[PoC-C](../evaluation/poc/PoC-C.md)） | **已写入完整报告**（5 项本地 PoC `26/26 PASS` + 三轮浏览器主路径/UI/异常路径全通过） | 未执行的人工研究/托管测量项已如实单列 | 2026-12-14 |
| 5 | Progress toward Production System：完成项、待设计/实现项、后续实际计划 | [完整报告 第 5 章](../../assignment3/DietLens_Assignment3_Report.md)、`development/status.md`、`development/roadmap.md` | **已写入完整报告**（含差距对照表与三阶段推进计划） | 按后续实际进展更新 | 2026-12-14 |
| 6 | Agentic Development Reflection：AI 编码/Agentic 使用、审查验证、迭代结果、成败经验；适用时说明 Harness | [完整报告 第 6 章](../../assignment3/DietLens_Assignment3_Report.md)、`development/worklog.md` | **暂留待补充**（按要求暂缓撰写） | 待后续补充完整反思 | 2026-12-14 |
| 7 | Open Issues and Risks：未解决缺口、问题和潜在风险 | [完整报告 第 7 章](../../assignment3/DietLens_Assignment3_Report.md)、`development/risks.md` | **已写入完整报告**（与 R-01 至 R-15 同步） | 随后续修复与决策持续更新 | 2026-12-14 |
| 8 | AI Tools Reflection：工具及贡献、优势局限、质量可靠性和效用评价 | [完整报告 第 8 章](../../assignment3/DietLens_Assignment3_Report.md)、`development/worklog.md` | **暂留待补充**（按要求暂缓撰写） | 待团队汇总真实 AI 工具体验后补齐 | 2026-12-14 |
| 9 | Team Member Contributions：每位成员对设计、开发、评估和整体方案的贡献 | [完整报告 第 9 章](../../assignment3/DietLens_Assignment3_Report.md) | **暂留待补充**（按要求暂缓撰写） | 全体成员逐一核填真实贡献与比例 | 2026-12-14 |

## 展示与提交要求

开发前整体审查已形成：[DietLens 项目整体审查](../project-review.md)。报告包含需求/设计/实现映射、当前测试证据、托管存储缺口和待团队讨论的问题；它不代表新的设计决策或 PoC 结果。

- 课堂展示安排在第 15 或第 16 周，具体场次由 Canvas 公布；每组 12 分钟，含问答，全体成员出席。
- 建议约 10 分钟展示和演示，预留问答时间；内容覆盖 refined design、关键决策、PoC 问题和结果、系统演示、AI coding/Harness（如适用）及开放问题。
- 需准备录制演示视频作为现场演示失败时的备选；slides 和 demo videos 须在展示场次开始前上传 Canvas。
- 最终材料通过 Canvas 提交，截止时间为 **2027-01-01 19:00**。正式要求还包括代码、设计文件和相应支持材料。
- 将展示反馈和问答纳入最终材料，并在提交前核对其对设计、风险、计划或结论的影响。

## 完成交付前检查

- 九项成果均有真实证据和明确状态；没有证据的内容保持待完成。
- 设计图、ADR 和变更记录与实际接受的设计及 PoC 结果一致。
- 代码链接和运行说明在干净环境中核验；演示视频和 slides 已按时上传。
- 团队成员贡献由团队核实；AI 工具反思来自实际使用记录。
- 展示反馈与问答已经纳入最终 artifacts。
