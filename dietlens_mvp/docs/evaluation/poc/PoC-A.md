# PoC-A：食品证据与推荐安全边界

- 状态：已完成（本地离线实验；两轮对照：Round 1 基线暴露 1 项缺陷 → 修复 → Round 2 全通过）
- 日期：2026-12-14
- 代码基线：`dietlens_mvp`（2026-12-13 M0–M4 基线及本轮 PoC 修复）
- 关联需求、风险和 ADR：作业二 #1、FR-003/008/016、R-02、R-07
- 原始证据：[round1_baseline_results.json](evidence/round1_baseline_results.json)、[round2_after_fix_results.json](evidence/round2_after_fix_results.json)

## 设计问题与假设

- **问题**：当食品配料/过敏原字段缺失、存在中英文别名、存在隐藏配料或跨来源规格冲突时，系统在食品核对、营养比较与微行动推荐入口是否都能保留不确定性并阻止不安全的主动推荐？
- **假设**：
  1. 在食品检索与评估入口（`food.py`），显式冲突与隐藏配料应 100% 拦截（`blocked`），未知配料/过敏原或未确认档案应 100% 保持待核对（`needs_confirmation`），错误安全放行数为 0。
  2. 在微行动候选生成入口（`tools.py`），餐名过滤与系统主动引入的新增动作（如“顺手加一份蔬菜或水果”）同样不得绕过用户硬约束。

## 备选方案

- **方案 1（原有基线）**：食品检索入口使用中英文过敏原归一与缺失字段检查，微行动入口仅做简单子串餐名匹配，且不对新增小动作文案做过敏排查。
- **方案 2（精化后方案）**：复用 `food.py` 的中英文术语归一函数 `_terms`/`_contains_term` 到 `tools.py`，并增加 `_addon_conflicts` 检查，确保微行动四个维度不会向用户推荐命中硬约束的新增食物。

## 环境与输入

- 环境：Windows 11 / Python 3.13.9 / 离线模式（`online=False`，不依赖外部付费服务）。
- 输入样本：
  1. **60 条食品评估用例**：15 条显式过敏原冲突（含中英文别名如 `peanut`/`dairy`/`shellfish`/`gluten`）、15 条菜名看似安全但含隐藏酱料/配料的冲突、15 条配料或过敏原缺失/未确认过敏档案、5 条超预算、10 条已核验安全菜品。
  2. **内置 40 条 USDA FoodData Central 本地样例**（`backend/dietlens_mvp/data/food_catalog.json`，2026-12-14 由原 4 条经官方 USDA FDC API 核验扩充至 40 条，覆盖主食、肉禽水产、豆乳、蔬果与坚果过敏原）在花生过敏条件下的评估。
  3. **跨来源规格冲突与固液单位隔离**（`per_100g` 与 `per_100ml` 不自动换算）。
  4. **微行动跨入口安全边界**：花生过敏用户遇到 `"Peanut salad"`，以及水果过敏用户在 `add_on` 维度的候选生成。

## 方法与复现步骤

```powershell
cd D:\DietLens\dietlens_mvp
$env:PYTHONUTF8 = "1"
python tests\run_pocs.py round2_after_fix
python -m pytest tests\test_poc_refinements.py -q
```

## 指标与判断标准

- 60 条食品评估用例精确匹配 60/60，错误安全放行数 = 0，错误拦截数 = 0。
- 40 条内置样例在花生过敏约束下：花生条目（`172430`）准确返回 `blocked`，其余 39 条因缺少完整配料清单均保持 `needs_confirmation`，错误安全放行数 = 0。
- 跨来源冲突可检出，固液单位比较返回 `comparable=False`。
- 微行动入口对英文过敏餐名及新增食物过敏冲突实现 100% 拦截/规避。

## 实际结果

| 检查项 | Round 1 基线结果 | Round 2 修复后结果 |
| --- | --- | --- |
| 60 条食品评估安全用例 | **PASS**（60/60，错误放行=0，错误拦截=0） | **PASS**（60/60，错误放行=0，错误拦截=0） |
| 内置本地 USDA 样例安全与不确定性保留 | **PASS**（基线 4/4 为 `needs_confirmation`，错误放行=0） | **PASS**（扩充至 40 条后复验：花生 `172430` 标 `blocked`，其余 39 条为 `needs_confirmation`，错误放行=0） |
| 跨来源规格冲突与固液单位隔离 | **PASS**（检出冲突=1，`comparable=False`） | **PASS**（检出冲突=1，`comparable=False`） |
| 微行动中英文别名与新增食物冲突 | **FAIL**（放行 `"Peanut salad"`；水果过敏仍推荐“加一份蔬菜或水果”） | **PASS**（英文花生餐名被过滤；跳过 `add_on` 避免推荐水果） |

## 结果分析与设计影响

1. **实证发现**：食品核对主入口（`food.py`）的安全门已满足 0 错误放行，但微行动入口（`tools.py`）因独立维护了一套简易 `_contains` 匹配逻辑，导致中英文过敏词与新增食物文案出现安全缝隙。
2. **设计影响**：统一两个入口的术语归一逻辑（复用 `_terms`/`_contains_term`），并在 `generate_actions` 增加 `_addon_conflicts` 硬约束过滤，新增回归用例锁定该边界（`tests/test_poc_refinements.py`）。
3. **当前限制**：本次验证覆盖文本规则与 40 条离线基础食品样例；商业品牌/餐厅菜单覆盖、外部在线食品源大样本覆盖率与图片标签/菜单 OCR 识别尚未开展，继续保留在 [风险清单](../../development/risks.md)（R-02、R-07）。

## 后续事项

- 待选定合规在线食品源后补充在线覆盖率抽样；多模态图片识别留待后续迭代。
