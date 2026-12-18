# PoC-04：微行动状态机、迟到反馈与跨周回顾统计

- 状态：已完成（本地 SQLite 跨周与状态回放全通过 + 2026-12-14 浏览器刷新重进与窗口提示复核通过）
- 日期：2026-12-14
- 代码基线：`dietlens_mvp`（M4 反馈窗口与执行日期回顾实现）
- 关联需求、风险和 ADR：作业二 #4、SRS 3.4、FR-007/009、UC-08/10、R-11（已关闭）、R-14（已关闭）、[ADR-001](../../design/decisions/ADR-001-feedback-window-24h.md)
- 原始证据：[five_pocs_final_results.json](evidence/five_pocs_final_results.json)、[2026-12-14-poc-and-browser.md](../validation/2026-12-14-poc-and-browser.md)

## 设计问题与假设

- **问题**：在跨自然周（`Asia/Shanghai` 时区）、24 小时反馈窗口截止后提交迟到反馈、同一行动多次修正反馈、缺少执行日期以及撤回回顾授权等边界场景下，微行动状态机与周期回顾统计能否精确对齐 SRS 口径且不发生重复计数或历史覆盖率篡改？
- **假设**：
  1. 采纳（`ADOPT`）不增加北极星完成数，跳过（`SKIP`）不增加未完成数，窗口未结束时覆盖率返回 `None`（前端展示“窗口进行中”而非“暂无反馈”）。
  2. 周日执行、周一（窗口截止后）补正为完成的微行动，北极星指标按自述 `performed_at` 归入执行所在原周（不计入次周），但已冻结的 24 小时窗口覆盖率/截止完成数不被迟到反馈改写。
  3. 同一 `action_id` 经“完成 → 部分完成 → 完成”三次提交/修正后，历史记录完整保留 3 条，北极星严格去重为 `1`。
  4. 缺少 `performed_at` 的完成自述不误入北极星并在 `unknowns` 中显式提示；撤回 `review_history` 授权立即拦截回顾访问。

## 环境与输入

- 环境：Windows 11 / Python 3.13.9 / 临时隔离 SQLite WAL 数据库（回顾时区固定为 `Asia/Shanghai`）。
- 输入场景：5 组核心状态与跨周回放场景 + 真实浏览器刷新重进与回顾页“窗口进行中”视觉复核。

## 方法与复现步骤

```powershell
cd D:\DietLens\dietlens_mvp
$env:PYTHONUTF8 = "1"
python tests\run_pocs.py five_pocs_final
python -m pytest tests\test_comprehensive_review.py -q
```

## 实际结果

| 检查项 | 结果 | 关键实测依据 |
| --- | --- | --- |
| 采纳≠完成、跳过≠失败、进行中窗口分母保护 | **PASS** | `north_star=0`、`adopted=1`、`closed_adoptions=0`、`feedback_coverage=None`、`not_done=0` |
| 跨周 `performed_at` 归周与 24h 迟到反馈窗口冻结 | **PASS** | 原周北极星=`1`、次周=`0`；原周截止统计保留 `partial=1 / completed=0`，未被周一迟到修正篡改 |
| 同行动 ID 多次修正去重计数 | **PASS** | 3 次反馈/修正均写入 `feedback_history`，北极星去重恒为 `1` |
| 缺少 `performed_at` 与超期无反馈保留未知 | **PASS** | `north_star=0`，`unknowns` 同时检出 `performed_date` 与 `action_feedback`，覆盖率 `0.0` |
| 撤回 `review_history` 授权阻断访问 | **PASS** | 抛出 `review_consent_required` |
| 浏览器刷新重进与“窗口进行中”文案复核 | **PASS** | 2026-12-14 浏览器实测刷新后完整保留状态/日期/备注；回顾页明确展示“窗口进行中”提示 |

## 结果分析与设计影响

1. **后端统计口径验证**：确认 `ComprehensiveReviewService` 同时满足“按执行日期归周去重的北极星指标”和“按已结束窗口冻结的历史覆盖率”两条 SRS 语义边界。
2. **实测驱动的界面改进**：在 2026-12-14 首轮浏览器实测中，我们发现窗口未结束时前端原先显示“暂无反馈”极易令用户误以为刚提交的“做到了”未保存；据此在 `WorkbenchScreen.tsx` 中增加了“窗口进行中”状态与说明文案，并经二次浏览器复验通过。
3. **产品规则定稿**：`FEEDBACK_WINDOW = 24 hours` 已于 2026-12-14 正式确认为最终产品规则并归档 [ADR-001](../../design/decisions/ADR-001-feedback-window-24h.md)（`Accepted`），风险 R-11 已关闭。
