# DietLens 系统分析与设计作业三报告（Part III: Design Refinement and Implementation）

- **项目名称**：DietLens — 基于 Web Agent 的个人饮食管理与微习惯干预系统
- **小组**：第二组
- **报告更新日期**：2026-12-16
- **代码仓库**：`https://github.com/woody668/dietlens_mvp`，本次核对基于 `feat/dietary-companion-20261215` 分支 `e1fe786` 及其本地未提交修改。提交后应在此补充最终 commit。
- **官方任务基线**：[System Analysis & Design Assignment_3.pdf](System%20Analysis%20%26%20Design%20Assignment_3.pdf)
- **前置提交基线**：作业一《DietLens 软件需求规格说明书》（2026-10-22）、作业二《DietLens 系统设计报告》（2026-11-18）

## 章节完成状态

| 章节 | 对应官方成果 | 当前状态 | 说明 |
| --- | --- | --- | --- |
| 第 1 章 | Summary | **已完成（初版）** | 基于 M0–M4 源码、5 项本地 PoC 与两轮浏览器实测撰写 |
| 第 2 章 | Refined Design | **初稿，待最终核对** | 含架构、关键决策和新版交互变化，图中旧页面名称需随最终截图核对 |
| 第 3 章 | Prototype and PoC | **初稿，待最终核对** | 含运行说明与覆盖表，新版页面映射和最终代码版本仍需核对 |
| 第 4 章 | PoC Evaluation | **已完成** | 将作业二 11 项问题收敛为 5 项本地实验（26/26 通过）+ 两轮浏览器复核 |
| 第 5 章 | Progress toward Production | **已完成** | 含完成/差距对照表与三阶段推进路线 |
| 第 6 章 | Agentic Development Reflection | **初稿，待团队核对** | 已记录可追溯的开发过程，需补团队实际审查与迭代经历 |
| 第 7 章 | Open Issues and Risks | **已完成** | 与 [风险清单](../docs/development/risks.md) 同步（R-01 至 R-15） |
| 第 8 章 | AI Tools Reflection | **初稿，待团队核对** | 已记录可核实的 Codex 使用，其他工具需按实际补充 |
| 第 9 章 | Team Member Contributions | **暂留待补充** | 须全体组员核对真实分工与比例后填写 |

---

# 1. Summary（项目摘要）

## 2026-12-16 更新说明

目前原型采用今日饮食对话入口，用户可先表达用餐情境，再按需要补充偏好、查看选餐卡片或记录实际餐食。选餐意向、微行动采纳和实际进食是不同状态；选中的餐食保留 24 小时供补记，实际记录由用户确认，支持改记或关闭。反馈可用于限定情境下的排序，用户可在设置中管理相关偏好和站内提醒。图片识别接口与上传页面已实现，真实模型识别准确率仍待评估。

12 月 16 日在 Windows / Python 3.12.7 环境运行全量测试得到 `313 passed`，前端构建通过。五项本地 PoC 的 26 项检查复跑通过。下文关于 12 月 14 日的数量、界面与耗时是当时的历史证据，不能代替对本次修改的浏览器回归；新版交互及其既有桌面验证见[设计与验证记录](../docs/evaluation/validation/2026-12-15-desktop-redesign.md)。

### 2026-12-18 交互衔接审计与缺陷修复

12 月 18 日对重构后的全栈交互与跨模块数据流进行了全面排查并完成修复：饮食回顾与餐食计划关联改为严格按当前有效餐位（`ActiveMealSlotRef.effective_to is None`）过滤已替换旧餐次与未激活备选计划；在计划校验、冲突替换、存储层和回顾时间线统一中英文餐次（`breakfast/lunch/dinner` 与 `早餐/午餐/晚餐`）归一；补强中英文过敏原及常见衍生物（蛋类菜品、坚果细分、虾蟹甲壳类、奶制品）匹配规则；首页自由对话通过 `.env` 接入阿里云百炼 `qwen4-max`（实测选餐与记餐场景均返回合规 JSON），并在无文本模型或请求失败时提供“手动选餐”兜底按钮；手动选餐补充微行动跟踪开关并修复同餐次修改被覆盖的问题；手动记餐自动关闭同日同餐次待补记选餐；已保存计划区分「生效中 / 部分生效 / 已被替换」并禁止对完全替换计划生成空采购清单；食品核对支持非冲突食品一键带入「记下这餐」；同步补回拍照识别组件样式，修正回顾时间线四列布局、任务恢复路由、库存保存后计划差额即时刷新、库存冲突保留“不确定数量”状态、采购调整输入框同步以及 `Asia/Shanghai` 时区日期一致性。复测结果：`pytest` **318 passed（18.76s）**、5 项本地 PoC **26/26 PASS**、前端 `tsc -b && vite build` **2.12s 通过**。

本阶段围绕作业二《DietLens 系统设计报告》落地并精化了独立可运行的 DietLens 全栈原型仓库 `dietlens_mvp`，基于 Python 3.13 + FastAPI + SQLite WAL 后端与 React + TypeScript + Vite 前端，完成了 M0–M4 核心业务闭环，覆盖无档案食品核对（40 条经官方 USDA FoodData Central API 核验的离线常见食品样例）、饮食档案与过敏确认、逐餐生效饮食计划（`ActiveMealSlotRef`）与局部冲突替换、多批次有效期共享库存与只读采购差额、独立实际餐食记录、微行动采纳与正式确立的 24 小时反馈窗口（[ADR-001](../docs/design/decisions/ADR-001-feedback-window-24h.md)）、按自述执行日期（`performed_at`，`Asia/Shanghai`）统计的周期回顾、Harness 任务恢复与数据导出/删除，并完成作业二 W01–W10 视觉风格迁移。

为在本地环境下严谨验证高风险设计假设，团队将作业二第 6 章的 11 项验证问题整合为 5 项可重复执行的本地实验（`PoC-01` 至 `PoC-05`），覆盖食品安全边界、计划版本与局部替换、30 场景多批次共享库存、微行动状态机与跨周回顾、复合任务故障恢复与 40 个越权负例。在 `PoC-01`/`PoC-02`/`PoC-05` 的首轮基线实测中，代码实际暴露出 5 项工程缺陷与 1 项并发隐患：微行动过滤未做中英文过敏词归一且未排查新增食物文案；计划幂等回执未校验 `slot_decisions` 差异；计划确认与快速记餐将业务写入和 Harness 任务收尾拆为两次事务，导致故障注入分裂及丢响应重试冲突；用户删除未级联清理操作回执；Harness 使用可变实例属性持有当前请求主体。团队逐项修复后开展二轮复验，5 项实验全部 26/26 检查项通过，自动化测试提升至 `263 passed`（14.56s）。

在设计演化上，Part III 在继承作业二“模块化单体 + 领域边界严格分离”主干的基础上，落地了四项经实验驱动的精化：跨入口统一中英文过敏归一与新增食物硬约束拦截；在 Harness 收拢单事务原子协调方法（`confirm_plan_atomic` / `cancel_plan_atomic` / `confirm_quick_log_atomic`）；引入 `ContextVar` 不可变请求上下文替代可变实例字段；扩展用户删除至全部关联操作回执，并通过 [ADR-001](../docs/design/decisions/ADR-001-feedback-window-24h.md) 将 24 小时反馈窗口固化为正式产品规则。同步开展的三轮浏览器实操验证了原版主流程与部分异常恢复。当前系统处于本地原型阶段；公网托管部署、目标 Postgres 迁移与真实认证、真实图片识别准确率、用户研究及真实账单压测仍待验证。

---

# 2. Refined Design（精化设计）

### 对话入口的新增设计

新版首页以自由对话为入口，按意图区分一般讨论、具体选餐、记录和回顾。用户可以跳过首次偏好引导，具体选餐前需确认过敏信息。模型负责理解输入，业务规则负责约束候选和正式写入。与作业二界面相比，这一调整减少了初次进入时的表单负担，同时保留用户确认、失败恢复和数据边界。新增流程与模块见[架构记录](../docs/design/architecture.md)和[变更记录](../docs/design/changelog.md)。

```mermaid
flowchart LR
  A["描述饮食情境"] --> B["澄清或展示建议"]
  B --> C["用户选择餐食"]
  C --> D["24 小时内补记或关闭"]
  D --> E["用户确认实际餐食"]
  E --> F["饮食记录与阶段回顾"]
  B --> G["采纳微行动"] --> H["后续反馈"] --> F
```

## 2.1 更新后的逻辑架构

Part III 延续作业二模块化单体架构，将自然语言理解与领域写入规则分开，并在 PoC 实测后强化了 **Harness 原子事务协调**、**请求级不可变上下文隔离** 与 **跨入口统一食品安全规则**。下图保留 12 月 14 日的模块视图，W01–W10 为作业二的页面编号，当前交互入口参见上方新版流程。

```mermaid
flowchart TD
  UI["React + TypeScript 前端 (W01-W10 页面 / assignment2-visual.css)"]
  API["FastAPI 接口层 (backend/api_server.py + auth.py)"]

  subgraph ORCH["任务编排与安全门 (Harness & Model)"]
    HARNESS["Harness 核心 (harness.py / ContextVar InvocationContext / 状态机 / 工具白名单 / 原子事务协调)"]
    ROUTER["ModelRouter & Provider (model_router.py / http_provider.py / Stub)"]
  end

  subgraph DOMAIN["确定性领域服务 (backend/dietlens_mvp/)"]
    PROF["档案与授权 (profile_workflow.py)"]
    FOOD["食品证据与安全门 (food.py / sources.py)"]
    PLAN["计划、清单与多批次库存 (planning.py)"]
    MEAL["实际餐食记录 (meal_records.py)"]
    ACT["微行动生成与提醒 (tools.py / reminders.py / preferences.py)"]
    REV["综合周期回顾 (comprehensive_review.py)"]
    PORT["数据导出与级联删除 (portability.py)"]
  end

  subgraph STORE["存储抽象与迁移 (repository.py)"]
    SQLITE["SQLiteStore WAL (已验证: 001-007 迁移)"]
    MEM["InMemoryStore (双存储回归验证)"]
    PG["PostgresStore (代码适配器 + 007 迁移草案, 待目标库验证)"]
  end

  UI -->|"/api JSON (含 operation_key / version)"| API
  API --> HARNESS
  API --> PROF
  API --> FOOD
  API --> PLAN
  API --> MEAL
  API --> REV
  API --> PORT
  HARNESS --> ROUTER
  HARNESS -->|"confirm_plan_atomic / cancel_plan_atomic"| PLAN
  HARNESS -->|"confirm_quick_log_atomic"| MEAL
  HARNESS --> ACT
  ACT -->|"复用 _terms / _contains_term"| FOOD
  REV --> MEAL
  REV --> ACT
  PROF -->|"过敏变更触发未来槽位 needs_recheck"| PLAN
  PROF --> STORE
  FOOD --> STORE
  PLAN --> STORE
  MEAL --> STORE
  HARNESS --> STORE
  PORT --> STORE
```

### 模块职责核对

| 层级 | 核心文件 | 精化后的关键职责 |
| --- | --- | --- |
| 接口与鉴权层 | `backend/api_server.py`、`backend/dietlens_mvp/auth.py` | 路由校验、资源归属检查、响应装配（合并行动权威反馈状态到任务视图）、统一调用 Harness 原子写入口 |
| 任务协调层 | `backend/dietlens_mvp/harness.py`、`model_router.py` | `ContextVar` 隔离每请求 `InvocationContext`；模型故障安全降级为 `manual_fallback` 且零业务写入；同事务协调业务写入、任务迁移、事件流与幂等回执 |
| 食品与微行动安全层 | `food.py`、`sources.py`、`tools.py` | 食品字段级未知/冲突保留、固液单位隔离、中英文过敏词统一归一；微行动餐名过滤与新增动作硬约束排查 |
| 计划/库存/餐食层 | `planning.py`、`meal_records.py` | `ActiveMealSlotRef` 逐餐生效历史、冲突逐项决策、备选延迟激活、多批次 FEFO 有效期只读分配、独立餐食记录与计划来源追溯 |
| 回顾与数据治理层 | `comprehensive_review.py`、`portability.py` | 按 `performed_at`（`Asia/Shanghai`）去重统计北极星、24 小时窗口冻结覆盖率、授权校验、全量导出与级联清理派生回执 |

## 2.2 部署架构：当前已验证本地视图 vs 目标托管视图

```mermaid
flowchart LR
  subgraph LOCAL["当前已验证本地运行架构 (2026-12-14 实测通过)"]
    B1["本地浏览器 (Desktop / 390x844 Mobile)"]
    VITE["Vite Dev / 静态构建 (127.0.0.1:5173)"]
    UVI["Uvicorn + FastAPI (127.0.0.1:8000, auth=demo)"]
    DB1["SQLite WAL 本地文件 (data/*.db, 自动迁移 001-007)"]
    CAT["内置 USDA 样例库 (food_catalog.json, 默认离线)"]
    B1 --> VITE -->|"/api 代理"| UVI
    UVI --> DB1
    UVI --> CAT
  end

  subgraph TARGET["后续目标托管部署架构 (Phase 2 待实施)"]
    B2["用户浏览器 (HTTPS)"]
    WEB["静态站点托管 (Vite dist)"]
    APP["容器化 FastAPI (平台绑定 0.0.0.0:$PORT)"]
    AUTH["Supabase Auth (JWT 校验)"]
    PGDB["托管 PostgreSQL (需先完成 001-007 初始化验证)"]
    B2 --> WEB
    B2 --> AUTH
    WEB -->|"HTTPS + Bearer JWT"| APP
    APP --> AUTH
    APP --> PGDB
  end
```

- **当前验证边界**：本地架构已完成全量自动化测试、Uvicorn 进程重启 SQLite API 读回、5 项 PoC 及两轮真实浏览器端到端验证。
- **目标托管前提**：在线部署需先补齐 Postgres 全量初始化脚本（`001`–`007`）、配置多源 CORS 与 HTTPS、接入真实 JWT 鉴权并验证持久存储与备份策略。

## 2.3 技术栈与核心工程模式

| 维度 | 选型 / 模式 | 在本原型中的具体落地点 |
| --- | --- | --- |
| 后端运行时 | Python 3.13 + FastAPI + Uvicorn | `pyproject.toml` 声明包映射 `backend/`；支持 `DIETLENS_STORAGE` / `DIETLENS_AUTH_MODE` 环境配置 |
| 前端技术栈 | React + TypeScript + Vite | `web/src/` 承载 W01–W10 页面组件；`web/src/styles/assignment2-visual.css` 落实“晨光餐盘”视觉系统与响应式断点 |
| 存储与迁移 | SQLite 3（WAL 模式）+ 版本化 SQL 迁移 | `backend/dietlens_mvp/migrations/001` 至 `007_active_meals_inventory_batches.sql`；同步保留 `InMemoryStore` 做双存储回归 |
| 并发与幂等模式 | `operation_key` 回执校验 + 乐观锁 `version` + 单库原子事务 | `planning.py`、`meal_records.py`、`harness.py` 同事务落库业务表、事件流、任务状态与 `operations` 回执表 |
| 安全边界模式 | Fail-Closed 未知拦截 + 严格语义分离 | 未知配料/过敏原标 `needs_confirmation`；计划确认不生成餐食记录；采购清单勾选不扣减实物库存；采纳不计入完成 |
| 并发请求隔离 | `contextvars.ContextVar` 不可变上下文 | `harness.py` 中 `InvocationContext(user_id, task_id)` 替代实例属性 `_active_user`/`_active_task` |

## 2.4 关键设计决策（D1–D6）

| 决策编号 | 决策主题 | 采纳方案 | 放弃的备选方案 | 实证与设计依据 |
| --- | --- | --- | --- | --- |
| **D1** | 复合确认路径事务边界 | 在 `Harness` 提供 `confirm_plan_atomic` / `cancel_plan_atomic` / `confirm_quick_log_atomic`，同事务提交业务写入、任务状态与回执 | 在 `api_server.py` 依次调用领域服务和 `harness.*_confirmed` | `PoC-02` 与 `PoC-05` Round 1 证实两步事务在故障后产生写入分裂，且丢响应重试会触发 `version_conflict` |
| **D2** | 计划版本与冲突替换粒度 | 采用 `ActiveMealSlotRef` 维护逐餐 `(meal_date, meal_slot)` 唯一当前生效来源及历史区间，冲突强制逐项选择保留或替换 | 沿用旧代码整日日期范围覆盖或拒绝部分重叠 | 严格对齐作业二 §2.5 语义；`PoC-02` 证实历史餐食来源 100% 保留且并发确认同一槽位无重复生效 |
| **D3** | 库存批次与清单耦合关系 | `InventoryItem` 拆分为同食材/单位多批次（含 `expires_on`、`quantity_band`）；跨计划按 FEFO 只读分配，采购勾选与手动调整永不写库存 | 简化为单品单总数，或勾选“已购买”自动加库存 | 避免过期批次误分配与多清单重复扣减；`PoC-03` 30 个场景验证未知数量与单位隔离语义稳定 |
| **D4** | 回顾指标双时钟口径与 24h 窗口规则（[ADR-001](../docs/design/decisions/ADR-001-feedback-window-24h.md)） | 正式确立 24 小时反馈窗口（`Accepted`）；北极星按自述执行日期 `performed_at`（`Asia/Shanghai`）归周去重；反馈覆盖率按 24h 窗口截止时间冻结；未满 24h 时前端显示“窗口进行中” | 用 `action.created_at` 替代执行日；自然日 23:59 或 72h 窗口；未满 24h 展示“暂无反馈” | 兼顾晚餐次日补填与周回顾及时性，修正旧代码北极星偏离；`PoC-04` 与浏览器复核通过，关闭 R-11 |
| **D5** | 跨入口食品安全术语归一 | 将 `food.py` 的中英文过敏词归一 `_terms`/`_contains_term` 复用到微行动 `tools.py`，并增设 `_addon_conflicts` 过滤新增动作文案 | 两个模块各自维护简单子串匹配 | `PoC-01` Round 1 检出英文 `"Peanut salad"` 被放行及水果过敏被推荐加水果，复用统一规则后零错误放行 |
| **D6** | 请求上下文隔离与删除边界 | 用 `ContextVar` 传递不可变请求主体；用户删除前按全部 `task_id`/`plan_id`/`record_id` 级联清理 `operations` 回执 | 使用 Harness 实例字段保存当前用户；仅按 `profile:`/`start:` 前缀删回执 | `PoC-05` 消除多线程并发跨用户覆盖隐患，并修复删除用户后旧回顾/记录回执残留漏洞 |

## 2.5 相对作业二的设计变更记录（Part II → Part III Change Log）

下表汇总相对作业二正式设计基线（2026-11-18）在实现与 PoC 验证阶段形成的实质性精化与变更，同步维护于 [设计变更记录](../docs/design/changelog.md)。

| 日期 | 变更范围 | 作业二/原基线状态 | Part III 精化后设计 | 变更动因 | 验证状态与证据 |
| --- | --- | --- | --- | --- | --- |
| 2026-12-12 | 计划与库存持久化模型（M2/M3） | 初始代码仅按计划范围整体替代，单品单库存；作业二定义了逐餐映射与批次概念 | 新增迁移 `007_active_meals_inventory_batches.sql`，落表 `active_meal_slots` 与多批次 `inventory_items`，并实现过敏变更联动未来槽位 `needs_recheck` | 对齐作业二 §2.5 领域模型并支持多批次 FEFO 与未知量 | **已验证**（`PoC-02`、`PoC-03` 30 场景、M2/M3 回归） |
| 2026-12-12 | 微行动时间与回顾口径（M4） | 旧实现未独立保存 `performed_at`，回顾曾以餐食记录数作为北极星 | 为 `Action` 增加 `decision_at`、`feedback_window_ends_at`（24h 滚动窗口）与 `performed_at` 反馈历史，按 `Asia/Shanghai` 区分执行归周与窗口冻结 | 纠正与 SRS §3.4 北极星指标的偏离，并于 2026-12-14 经 [ADR-001](../docs/design/decisions/ADR-001-feedback-window-24h.md) 正式确认 24h 窗口规则 | **已验证**（`PoC-04`、`test_comprehensive_review.py`，关闭 R-11） |
| 2026-12-13 | 任务响应与模型降级传递 | 任务响应携带过期候选副本；模型异常降级未完整透传前端 | API 将选中行动权威反馈记录合并进任务视图；透传 `manual_fallback` 状态并保留用户输入草稿 | 修复重进页面丢失最新反馈日期/备注问题并明确手动接管入口 | **已验证**（R-14 已关闭；2026-12-14 浏览器刷新重进实测通过） |
| 2026-12-14 | 微行动跨入口过敏与新增动作安全门 | `tools.py` 仅做餐名子串过滤，未校验中英文别名与新增动作文案 | 复用 `food.py` `_terms`/`_contains_term`，新增 `_addon_conflicts` 避开命中硬约束的新增食物维度 | `PoC-01` Round 1 实测暴露英文花生餐名放行与水果过敏推荐冲突 | **已验证**（`PoC-01` Round 2 `4/4 PASS`，`test_poc_refinements.py`） |
| 2026-12-14 | 计划确认与快速记餐单事务原子提交 | 幂等回执未校验 `slot_decisions`；API 业务确认与 Harness 任务关闭分两次事务 | 回执校验 `plan_id` 与 `slot_decisions`；新增 `Harness.confirm_plan_atomic` / `cancel_plan_atomic` / `confirm_quick_log_atomic` 单事务提交 | `PoC-02`/`PoC-05` Round 1 故障注入暴露写入分裂与丢响应重试 `version_conflict` | **已验证**（`PoC-02` `6/6`、`PoC-05` `6/6`，`263 passed`） |
| 2026-12-14 | Harness 并发上下文与删除回执边界 | Harness 使用可变实例属性；`delete_user_data` 仅按 `profile:`/`start:` 前缀清回执 | 迁移至 `ContextVar` 不可变 `InvocationContext`；删除前级联清理所有用户 `task_id`/`plan_id`/`record_id` 关联回执 | `PoC-05` Round 1 检出并发隔离隐患与删除后回顾/记录回执残留 | **已验证**（`PoC-05` 6 线程隔离与清理检查通过） |
| 2026-12-14 | 进行中 24h 反馈窗口回顾界面呈现 | 24h 窗口未结束时回顾页显示“暂无反馈”，易与已提交完成反馈矛盾 | 在 `WorkbenchScreen.tsx` 明确展示“窗口进行中”及说明文案，同步修复 4 处响应式/对比度 CSS 细节 | 首轮浏览器实测暴露用户理解歧义与窄屏样式瑕疵 | **已验证**（`npm run build` 900ms + 二轮浏览器 5/5 复核通过） |

---

# 3. Prototype and PoC（原型与运行说明）

## 3.1 代码仓库与目录结构

- **仓库地址**：`https://github.com/woody668/dietlens_mvp`（本仓库为独立纯代码仓库，构建、运行、测试与 PoC 脚本均自包含于 `dietlens_mvp/` 内，不依赖任何外部目录；最终提交前须将 2026-12-14 本轮本地变更推送至远端）。
- **目录结构**：

```text
dietlens_mvp/
├── assignment3/                    # 作业三官方要求与本完整报告
├── backend/
│   ├── api_server.py               # FastAPI 入口、鉴权与路由
│   └── dietlens_mvp/               # 领域模型、Harness、服务与 SQLite/Postgres 存储
│       ├── data/food_catalog.json  # 40 条内置可追溯 USDA 常见食品样例
│       └── migrations/             # 001-007 SQLite 迁移及 postgres/007 草案
├── web/                            # React + TypeScript + Vite 前端（含 W01-W10 样式）
├── tests/                          # 自动化回归测试（当前 318 项）与 PoC 执行脚本 run_pocs.py
├── docs/                           # 设计、开发状态、风险与 PoC/浏览器验证证据归档
└── pyproject.toml                  # Python 包与依赖配置
```

## 3.2 本地安装、启动与验证步骤（Windows PowerShell）

环境要求：Python 3.11+（本轮实测 Python 3.13.9）、Node.js 20+（本轮实测 Node 24.16.0 / npm 12.2.0）。

### 1）安装依赖并启动后端 API（端口 `8000`）

```powershell
cd D:\DietLens\dietlens_mvp
python -m pip install -e ".[server,test]"
$env:DIETLENS_STORAGE = "sqlite"
$env:DIETLENS_AUTH_MODE = "demo"
$env:DIETLENS_DB = "data\local_demo.db"
$env:DIETLENS_FOOD_ONLINE_SOURCES = "false"
python -m uvicorn backend.api_server:app --host 127.0.0.1 --port 8000
```

> 说明：若尚未执行 `pip install -e .`，启动前可临时设置 `$env:PYTHONPATH = "$PWD\backend;$PWD"`。首次启动会自动创建 `data\` 目录并执行 `001`–`007` SQLite 迁移。

### 2）启动前端开发服务器（端口 `5173`）

```powershell
cd D:\DietLens\dietlens_mvp\web
npm ci
npm run dev -- --host 127.0.0.1 --port 5173
```

浏览器访问 `http://127.0.0.1:5173` 即可使用全部原型功能（Vite 自动将 `/api` 转发至 `127.0.0.1:8000`）；首次访问无需建立饮食档案即可进入“食品核对”页面检索内置样例。

### 3）一键复现测试、前端构建与 5 项 PoC 实验

```powershell
# 全量 Python 自动化回归（2026-12-18 实测结果: 318 passed in 18.76s）
cd D:\DietLens\dietlens_mvp
$env:PYTHONUTF8 = "1"
python -m pytest -q

# 运行全部 5 项本地 PoC 实验（2026-12-18 实测结果: PoC-01~05 共 26/26 PASS）
python tests\run_pocs.py five_pocs_final

# 前端 TypeScript 类型检查与 Vite 生产构建（2026-12-18 实测结果: 2.12s 通过）
cd D:\DietLens\dietlens_mvp\web
npm run build
```

## 3.3 部署边界说明

依据作业三官方说明（*"and, if available, deployment details (URL, trial account)"*），当前原型以 **本地独立运行演示** 为交付形态，默认采用 SQLite WAL 本地文件持久化、`DIETLENS_AUTH_MODE=demo` 本地演示用户以及离线 USDA 样例库（设置 `DIETLENS_FOOD_ONLINE_SOURCES=true` 可按需开启外部在线食品查询）。公网托管地址、HTTPS 域名、Supabase Auth 真实登录态与托管 PostgreSQL 数据库当前尚未部署，相关实施前置条件与步骤详见第 5 章与第 7 章（R-05、R-09）。

## 3.4 14 个用例（UC-01 ~ UC-14）实现覆盖与未覆盖清单

| 用例编号 | 用例主题 | 对应前端原型 | 主要代码模块 | 当前原型实现与验证状态 | 明确未覆盖范围 |
| --- | --- | --- | --- | --- | --- |
| **UC-01** | 档案初始化与硬约束确认 | W01、W10 | `profile_workflow.py`、`App.tsx` | **已实现并验证**：预览/确认、版本号冲突、过敏留空保持未知、明示“无”才确认空过敏（`pytest` + 浏览器实测） | 复杂多阶段首次引导访谈 |
| **UC-02** | 图文食品识别与字段核对 | W02 | `food.py`、`vision.py`、`sources.py`、`FoodScreen.tsx` | **文本核对与上传图片识图均已实现**：无档案检索 40 条 USDA 样例、上传食品/配料表图片（须勾选授权后外传，不留存原图）调用 OpenAI 兼容视觉模型（默认适配阿里云百炼 `qwen4-max`）提取字段并接入确定性过敏拦截，且绝不自动标“安全”（`test_vision.py` + `PoC-01`） | 真实视觉模型大样本准确率评测（待填入 API Key 后抽样） |
| **UC-03** | 食品营养比较与单位隔离 | W02 | `food.py:compare_nutrient` | **已实现并验证**：同单位数值比较、跨来源冲突检出、`per_100g`/`per_100ml` 拒绝自动换算（`PoC-01` + `test_food.py`） | 大样本在线食品库覆盖率验证 |
| **UC-04** | 菜单筛选与情境推荐安全门 | W02、W06 | `food.py`、`tools.py` | **核心安全门已实现并验证**：60 条安全用例零错误放行、中英文过敏归一、预算与隐藏配料拦截（`PoC-01`） | 完整外卖/食堂长菜单解析与实时供应核验 |
| **UC-05** | 餐食计划创建、版本与局部替换 | W03 | `planning.py`、`PlanScreen.tsx`、`SavedPlans.tsx` | **已实现并验证**：1–7 天计划预览/确认、`ActiveMealSlotRef` 逐餐冲突保留/替换、备选计划延迟激活、过敏变更触发 `needs_recheck`（`PoC-02` + 浏览器实测） | 真人受试者“局部替换 vs 先关旧计划”操作负担对比 |
| **UC-06** | 采购清单生成与手动进度 | W03 | `planning.py`、`ShoppingPanel.tsx` | **已实现并验证**：仅聚合生效餐次、来源追溯、旧清单自动 `stale`、手动差额调整与采购/准备状态不写库存（`PoC-03` + `pytest`） | 采购单跨设备共享与价格自动抓价 |
| **UC-07** | 实际餐食独立记录与修改 | W05 | `meal_records.py`、`MealJournal.tsx` | **已实现并验证**：独立记餐/从计划预填、未知份量、预览/原子确认、乐观锁修改与删除、历史原计划来源保留（`PoC-02`、`PoC-05` + `pytest`） | 语音/图片快捷记餐 |
| **UC-08** | 综合周期回顾与进展呈现 | W08 | `comprehensive_review.py`、`WorkbenchScreen.tsx` | **核心指标已实现并验证**：按 `performed_at` 归周去重北极星、24h 冻结覆盖率、“窗口进行中”提示、计划/实际时间线与未知项说明（`PoC-04` + 浏览器实测） | 餐次/营养字段级完整覆盖率计算、6 人卡片理解度研究 |
| **UC-09** | 情境化微行动提案与采纳 | W06 | `harness.py`、`tools.py`、`App.tsx` | **已实现并验证**：4 类微行动生成、过敏与新增动作硬约束过滤、候选切换事件追溯、采纳/跳过分离（`PoC-01`、`PoC-04` + 浏览器实测） | 12 类障碍情境 6 人可用性测试与长期偏好阈值研究 |
| **UC-10** | 行动提醒、执行反馈与修正 | W07 | `reminders.py`、`harness.py`、`App.tsx` | **已实现并验证**：提醒仅限已采纳行动、24h 窗口（[ADR-001](../docs/design/decisions/ADR-001-feedback-window-24h.md)）、执行日期录入、迟到反馈与多次修正历史、刷新重进完整恢复（`PoC-04` + 浏览器实测） | 移动端系统推送通知 |
| **UC-11** | 任务中断恢复与故障手动降级 | W09 | `harness.py`、`SettingsScreen.tsx` | **全链路已实现并验证**：模型坏 JSON/连接故障零写入降级 `manual_fallback` 与手动接管、过敏未确认停止与补充恢复（不自动采纳）、原子确认零分裂、丢响应幂等重放（`PoC-05` + 三轮浏览器实测） | 7 天草稿服务端定时清理 |
| **UC-12** | 档案更新、约束变更与冲突处理 | W10 | `profile_workflow.py`、`SettingsScreen.tsx` | **已实现并验证**：档案乐观锁更新、硬约束变更联动未来餐次 `needs_recheck` 与库存差额转 `unknown`（`PoC-02`、`PoC-03` + `pytest`） | 变更后对所有历史草稿自动批量重估提示 |
| **UC-13** | 授权治理、数据导出与确认删除 | W10 | `portability.py`、`store.py`、`auth.py` | **本地核心机制已实现并验证**：细粒度授权校验（撤回即拦截回顾）、JSON 导出、显式确认级联删除主数据与全部操作回执、40 越权负例全拦截（`PoC-04`、`PoC-05`） | Supabase Auth 真实线上 JWT、双账号线上隔离、备份保留周期与定时清理任务 |
| **UC-14** | 多批次库存维护与跨计划共享 | W04 | `planning.py`、`InventoryScreen.tsx` | **已实现并验证**：同食材/单位多批次、有效期 FEFO 分配、过期忽略、未知数量传播 `unknown`、固液单位隔离（`PoC-03` 30 场景 + `pytest`） | 条码扫码入库与线上 Postgres 迁移 `007` 验证 |

---

# 4. PoC Evaluation（实验评估）

## 4.1 作业二 11 项验证问题收敛为 5 项本地实验的映射说明

作业二第 6 章共提出 11 项待验证设计问题与 3 项补充原型研究。其中部分问题在领域边界与工程路径上高度耦合（如食品规则与预算/文本比较、复合任务恢复与权限/删除边界），而另有 3 类事项需要外部真人受试者、多模态服务或真实云账单。为此，本阶段将可在本机高保真复现的 **8 项核心设计/工程问题收敛为 5 项结构化本地 PoC 实验（`PoC-01` ~ `PoC-05`）**，统一由可复现脚本 [tests/run_pocs.py](../tests/run_pocs.py) 驱动并导出原始 JSON 证据；其余 3 类外部/人工研究项单列为未执行项，保持证据边界清晰。

| 作业二编号 | 优先级 | 作业二设计问题 | 本阶段归属实验 | 当前验证状态 |
| --- | --- | --- | --- | --- |
| **#1** | P0 | 食品证据与推荐安全性（60 案例） | **PoC-01**（[PoC-A.md](../docs/evaluation/poc/PoC-A.md)） | **已完成（4/4 PASS）**：含两轮对照修复 |
| **#2** | P1 | 图文识别、营养比较与菜单筛选 | **PoC-01**（文本比较/单位隔离）+ 未执行（图像） | 文本规则与单位隔离已完成；**多模态图像识别未执行** |
| **#3** | P0 | 计划换版、重叠与历史记录一致性 | **PoC-02**（[PoC-B.md](../docs/evaluation/poc/PoC-B.md)） | **机制与并发已完成（6/6 PASS）**；真人操作负担对比未执行 |
| **#4** | P0 | 微行动采纳、执行与迟到反馈统计 | **PoC-04**（[PoC-04.md](../docs/evaluation/poc/PoC-04.md)） | **已完成（5/5 PASS）** + 浏览器刷新与窗口提示复核 |
| **#5** | P1 | 微行动分类、首次校准与提醒（6 人研究） | 未执行（人工研究） | 仅自动化规则在 `pytest` 覆盖；**12 类障碍与 6 人交互研究未执行** |
| **#6** | P1 | 阶段回顾的理解与决策价值（6 人研究） | 未执行（人工研究） | 统计边界由 `PoC-04` 覆盖；**6 人形成性研究与四类卡片评估未执行** |
| **#7** | P0 | 多清单共享库存与扣减（30 场景） | **PoC-03**（[PoC-03.md](../docs/evaluation/poc/PoC-03.md)） | **已完成（5/5 组、30/30 场景 PASS）** |
| **#8** | P1 | 整餐预算检查 | **PoC-01** + `test_food.py` | 餐品超预算与基础价格核对已完成；套餐拆分/实时平替待扩充 |
| **#9** | P1 | 复合意图与任务恢复 | **PoC-05**（[PoC-C.md](../docs/evaluation/poc/PoC-C.md)） | **已完成（6/6 PASS）**：含故障注入两轮对照修复 |
| **#10** | P1 | 权限、删除与故障恢复（40 越权负例） | **PoC-05**（[PoC-C.md](../docs/evaluation/poc/PoC-C.md)） | **已完成本地验证（40/40 拦截 + 删除清回执）**；线上 Auth 待部署 |
| **#11** | P2 | 模型与食品源时效性、成本与 100 并发压测 | 未执行（专项测量） | 仅有本地 3 类真实模型结构校验（12-13）；**真实账单与云端长稳压测未执行** |

## 4.2 五项本地 PoC 实验总览与实测详情

全部 5 项实验均在 Windows 11 / Python 3.13.9 / 临时隔离 SQLite WAL 数据库（`online=False`）下运行。原始结果文件：
- Round 1 修复前基线（PoC-01/02/05）：[round1_baseline_results.json](../docs/evaluation/poc/evidence/round1_baseline_results.json)
- Round 2 修复后对照（PoC-01/02/05）：[round2_after_fix_results.json](../docs/evaluation/poc/evidence/round2_after_fix_results.json)
- 全部 5 项实验最终全量记录：[five_pocs_final_results.json](../docs/evaluation/poc/evidence/five_pocs_final_results.json)

| 实验编号 | 实验主题 | 对应作业二 | Round 1 基线 | Round 2 / 最终结果 | 暴露与修复的实质问题 | 详细记录 |
| --- | --- | --- | --- | --- | --- | --- |
| **PoC-01** | 食品证据与推荐安全边界 | #1、#2(文本)、#8 | `3/4 FAIL` | **`4/4 PASS`** | 修复微行动中英文过敏归一缺失与新增食物文案冲突 | [PoC-A.md](../docs/evaluation/poc/PoC-A.md) |
| **PoC-02** | 计划版本与局部替换 | #3 | `4/6 FAIL` | **`6/6 PASS`** | 修复同键异决策漏检与 API 计划确认两步事务写入分裂 | [PoC-B.md](../docs/evaluation/poc/PoC-B.md) |
| **PoC-03** | 多批次共享库存与多清单差额边界 | #7 | — | **`5/5 PASS`（30 场景）** | 30/30 场景验证 FEFO 分配、未知量传播与单位/库存隔离 | [PoC-03.md](../docs/evaluation/poc/PoC-03.md) |
| **PoC-04** | 微行动状态机、迟到反馈与跨周回顾 | #4 | — | **`5/5 PASS`** | 后端全过；同步由浏览器复核驱动优化“窗口进行中”文案 | [PoC-04.md](../docs/evaluation/poc/PoC-04.md) |
| **PoC-05** | 复合任务、故障恢复与权限删除边界 | #9、#10 | `4/6 FAIL` | **`6/6 PASS`** | 修复快速记餐写入分裂/重试冲突、回执残留与并发上下文隐患 | [PoC-C.md](../docs/evaluation/poc/PoC-C.md) |
| **合计** | **5 项本地实验** | **覆盖 8 项问题** | **基线检出 5 缺陷 + 1 隐患** | **`26/26 PASS`** | **新增 10 项双存储回归（`263 passed`）** | [poc/README.md](../docs/evaluation/poc/README.md) |

---

### PoC-01：食品证据与推荐安全边界（#1、#2 文本、#8）

- **设计问题与假设**：在配料/过敏原缺失、隐藏配料、中英文过敏词别名、超预算和跨来源单位冲突下，食品核对与微行动推荐入口均应实现零错误安全放行，并完整保留未知/冲突标记。
- **方法与样本**：构造 **60 条食品评估用例**（15 条显式过敏原冲突含英文别名、15 条菜名看似安全但含隐藏酱料/配料、15 条缺失配料或未确认过敏档案、5 条超预算、10 条已核验安全餐品），叠加 40 条内置 USDA 常见食品样例（由原 4 条经官方 USDA FDC API 核验扩充至 40 条）在花生过敏下的评估、跨来源冲突与 `per_100g`/`per_100ml` 比较，以及微行动中英文别名与新增动作安全测试。
- **实际结果**：
  - **Round 1 基线（`3/4 FAIL`）**：食品主评估 60/60 精确匹配（错误放行 0），基线 4 条本地样例全标 `needs_confirmation`，跨来源冲突检出 1 处且固液比较 `comparable=False`；但微行动入口暴露真实漏洞——花生过敏放行了 `"Peanut salad"`，且水果过敏仍生成“加一份蔬菜或水果”建议。
  - **修复与最终复验（`4/4 PASS`）**：在 `backend/dietlens_mvp/tools.py` 复用 `food.py` 的 `_terms`/`_contains_term` 中英文术语归一并增加 `_addon_conflicts` 过滤，同时将离线食品库扩充至 40 条真实 USDA SR Legacy 食品；复验中 `"Peanut salad"` 被过滤、水果过敏自动规避水果新增维度，40 条本地样例在花生过敏下准确拦截花生（`172430` 标 `blocked`）且其余 39 条保持 `needs_confirmation`（错误放行 0），全部 4 项检查通过。
- **对设计的影响**：确立“所有推荐入口共享同一套硬约束术语归一器，且系统自动引入的新增食物维度须二次经过硬约束门控”的工程约束。

---

### PoC-02：计划版本与局部替换（#3）

- **设计问题与假设**：`ActiveMealSlotRef` 逐餐映射在部分重叠、备选延迟激活、双线程并发竞争、同键重试、过敏变更与确认故障下，应保证同一 `(meal_date, meal_slot)` 生效引用恒 ≤ 1、历史餐食来源 100% 保留且零写入分裂。
- **方法与样本**：在隔离 SQLite WAL 库中设计 6 组实验：跨日局部替换与历史来源核查、备选计划保存与显式激活、2 线程并发确认同一空闲餐位、同 `operation_key` 不同 `slot_decisions` 重试、更新过敏原联动 5 个未来槽位、在计划确认与任务关闭间注入故障异常。
- **实际结果**：
  - **Round 1 基线（`4/6 FAIL`）**：局部替换唯一性（生效槽位 3 个无重复、旧清单 `stale`、历史餐食保留原 `plan_id`）、备选激活、双线程并发（1 `ok` / 1 `plan_replacement_required`）与过敏更新（5/5 未来槽位 `needs_recheck`，跨计划差额 `unknown`）均通过；但暴露两项缺陷：① 同 `operation_key` 传入不同 `slot_decisions` 未报错而是静默返回旧回执；② 故障注入后计划变为 `confirmed` 而 Harness 任务停留在 `created`，产生状态分裂。
  - **修复与 Round 2（`6/6 PASS`）**：在 `planning.py` 为幂等回执增加 `slot_decisions` 载荷比对并抛 `operation_conflict`；在 `harness.py` 新增 `confirm_plan_atomic` / `cancel_plan_atomic` 并在 `api_server.py` 接入单事务提交。复验后故障注入实现整事务回滚（计划 `draft`、任务 `created`），6/6 全通过。
- **对设计的影响**：将“复合业务确认必须与任务收尾合并为单数据库事务”以及“幂等回执必须校验核心业务决策载荷”固化为系统级一致性契约。

---

### PoC-03：多批次共享库存与多清单差额边界（#7）

- **设计问题与假设**：同一食材多批次不同有效期、多生效计划共享库存、未知数量批次以及用户手动维护采购清单时，系统须严格执行 FEFO 有效期分配、排除过期批次、禁止将未知数量当作 0、隔离 `g`/`ml` 单位，且采购勾选与差额调整绝不修改实物库存。
- **方法与样本**：在应用迁移 `007_active_meals_inventory_batches.sql` 的隔离 SQLite 库上执行 **30 个结构化场景**（5 组检查：FEFO 多批次有效期 5 例、跨两份有效计划共享库存 5 例、未知数量批次传播 5 例、固液单位隔离与手动清单状态不扣库存 5 例、满覆盖/非法输入/越权/乐观锁/过敏重核边界 10 例）。
- **实际结果（`5/5 PASS`，30/30 场景通过）**：
  - 过期 500g 批次被忽略，仅按到期日先后只读分配有效 180g + 100g，面对 350g 需求得出差额 `70.0g`（`shortage`），3 个批次原库数量不变；
  - 前序计划消耗完 280g 后，后序计划 200g 需求差额准确为 `200.0g`，跨计划总差额 `270.0g`，无重复扣减；
  - 含未知数量批次时返回 `needed=None`、`gap_status="unknown"`；
  - `ml` 与 `g` 严格分列，调整采购/准备状态并调减 `-50ml` 后差额由 `150.0ml` 变为 `100.0ml`，实物库存保持 `100.0ml` 未变；
  - 10 项数值/校验/越权/版本冲突/过敏联动边界用例 10/10 通过。
- **对设计的影响**：证实 M2/M3 多批次库存数据模型与只读跨计划分配算法能够稳定维持“计划 ≠ 清单 ≠ 库存”的领域边界；托管 Postgres 上的迁移 `007` 保留为线上验证前置条件（R-09）。

---

### PoC-04：微行动状态机、迟到反馈与跨周回顾统计（#4）

- **设计问题与假设**：微行动在采纳、跳过、24 小时窗口进行中、跨自然周（`Asia/Shanghai`）提交迟到反馈、同一行动多次修正、缺少 `performed_at` 及撤回回顾授权时，北极星指标与冻结窗口覆盖率须互不混淆且零重复计数。
- **方法与样本**：在隔离 SQLite 库运行 5 组确定性跨周与状态回放检查，并结合真实浏览器验证反馈刷新重进与进行中窗口的界面呈现。
- **实际结果（`5/5 PASS` + 浏览器实测通过）**：
  - 仅采纳与跳过场景：`north_star=0`、`adopted=1`、`closed_adoptions=0`、`feedback_coverage=None`、`not_done=0`（验证采纳≠完成、跳过≠失败、进行中窗口不误入分母）；
  - 周日执行、周一（超过 24h 窗口后）补正为完成：原周 `w1_north_star=1`、次周 `w2_north_star=0`，同时原周已冻结窗口统计保持 `deadline_partial=1 / deadline_completed=0`，未被迟到反馈改写；
  - 同 `action_id` 连续提交/修正 3 次（完成 → 部分完成 → 完成）：`feedback_history` 保留全部 3 条记录，北极星严格去重为 `1`；
  - 缺少 `performed_at` 与超期无反馈分别在 `unknowns` 中显式检出 `performed_date` 与 `action_feedback`；
  - 撤回 `review_history` 授权立即抛出 `review_consent_required` 阻断访问。
- **对设计的影响**：后端双时钟口径验证通过，并据此于 2026-12-14 归档正式决策 [ADR-001](../docs/design/decisions/ADR-001-feedback-window-24h.md)（`Accepted`）确立 24 小时反馈窗口规则；同步结合浏览器实测在 `WorkbenchScreen.tsx` 增加了“窗口进行中”状态展示与说明文案。

---

### PoC-05：复合任务、故障恢复与权限删除边界（#9、#10）

- **设计问题与假设**：面对模型坏 JSON/超时、快速记餐草稿篡改、故障中断、丢响应同键重试、高并发重复提交、多用户并发执行、越权访问及全量删除时，系统应实现零非预期写入、零状态分裂、零越权泄露与零派生回执残留。
- **方法与样本**：注入坏 JSON/超时 Provider 验证降级与手动接管；在快速记餐业务写与任务收尾间注入异常并模拟丢响应重试；执行 100 次同键提交与 10 线程同版本并发修改；运行 6 线程双用户 18 次交错调用；通过 API 测试 40 个跨用户/缺 Token 越权负例；执行用户删除后核查主表与 `operations` 回执表。
- **实际结果**：
  - **Round 1 基线（`4/6 FAIL` + 1 并发隐患）**：模型故障降级（均记录 `manual_fallback` 零写入且可手动完成）、100x 幂等（仅 1 条）+ 10 路并发（1 成功 / 9 `version_conflict`）、40 个越权负例（40/40 返回 401/403，0 泄露）均通过；但暴露两项真实缺陷与一项并发隐患：① 快速记餐故障注入产生分裂（记录=1 但任务仍 `created`），随后重试直接报 `version_conflict` 无法恢复；② `delete_user_data` 后回顾回执与餐食记录回执残留在 `operations` 表；③ 代码核查发现 Harness 使用可变实例字段 `_active_user`/`_active_task`。
  - **修复与 Round 2（`6/6 PASS`）**：在 `harness.py` 实现 `confirm_quick_log_atomic` 单事务提交与同键重放，并改用 `ContextVar` 不可变 `InvocationContext`；在 `store.py` 扩展 `delete_user_data` 级联清理全部关联回执。复验后故障零分裂、丢响应重试幂等返回同记录、6 线程 18 次交错零串扰、全部派生回执彻底清理且其他用户数据不受影响。
- **对设计的影响**：形成完整的单事务恢复、请求级上下文隔离与全量删除清理闭环，10 项双存储回归测试（`tests/test_poc_refinements.py`）持续守护相关边界。

## 4.3 三轮真实浏览器端到端验证、异常恢复实测与 5 处 UI/UX 精化

2026-12-14 在干净本地数据库下启动前后端（`http://127.0.0.1:5173`），完成三轮真实浏览器走查与修复（详细步骤见 [2026-12-14 验证记录](../docs/evaluation/validation/2026-12-14-poc-and-browser.md)）：

- **5 条核心主流程全通过（零 5xx 响应、零控制台错误）**：① 无档案直接访问 `/#food` 检索“燕麦”返回 USDA 样例并标示配料/过敏原待核对；② 设置预算 30 元与花生过敏并刷新持久化读回；③ 微行动过滤“花生拌面”、提交日期与备注反馈并在整页刷新后完整恢复、回顾页北极星更新为 `1`；④ 计划同一餐次冲突时弹出保留/替换单选并完成逐餐替换；⑤ 390×844 移动端视口四个核心页面无页面级横向溢出。
- **首轮检出并经二轮复验通过的 5 处 UI/UX 细节**：
  1. 解除 `.quiet-button` 固定 `36px` 宽度，修复 796px 视口操作按钮竖排折行；
  2. 优化 `.meal-flow-card .feedback-choice` 为浅色高对比度卡片，解决暗底可读性问题；
  3. 回顾页针对进行中的 24h 反馈窗口新增“窗口进行中”状态与说明文案，消除与已提交反馈的视觉矛盾；
  4. 修复计划/库存“数量不清楚”复选框对齐与冲突替换面板全宽布局，提升禁用态按钮文字对比度；
  5. 补全顶栏“设置”二字、为 390px 欢迎卡片右上角图标预留右侧间距、将 4 步进度条改为 2×2 网格消除局部横向滚动条。
- **三轮专项实测：2 条异常路径与 40 条扩充食品库全通过（零 5xx、零控制台错误）**：
  1. **模型连接故障降级（`manual_fallback`）**：配置不可达本地模型端口（`http://127.0.0.1:19999/v1`）并发送“午餐可选鸡肉饭和花生拌面”，真实 `OpenAICompatibleProvider` 触发连接失败后，页面清晰提示“自动整理暂时不可用。我保留了你的输入，请检查下面的内容；也可以直接手动填写。”，完整保留原描述并支持通过手动表单继续推进。
  2. **过敏未确认停止与补充恢复**：建档时过敏原留空，确认餐次后安全停在“这一餐暂时停在这里”并引导“确认过敏信息”；补充“花生”保存后按钮自动更新为“过敏信息已补充，继续核对这一餐”，点击后新建任务预填“午餐”与“鸡肉饭、花生拌面”要求人工二次核对，确认后过滤“花生拌面”、仅给出“鸡肉饭”候选且未自动采纳（关闭 R-03、R-13）。
  3. **40 条离线食品库双状态核对**：无档案下快捷检索“鸡胸肉”（`171077`）展示来源资料；确认花生过敏后检索“花生”（`172430`）显示 `与条件冲突`，检索“鸡胸肉”显示 `需要核对`（零错误放行）。

## 4.4 明确未执行的验证项

以下作业二原计划中的研究与托管测量项在本阶段未执行，保留原始空白边界，不以本地自动化测试替代：

| 未执行项 | 对应作业二 | 未执行原因 | 后续补齐条件 |
| --- | --- | --- | --- |
| 多模态食品包装/菜单图片识别大样本准确率评估 | #2（图像） | 已完成上传图片识图前后端与授权/安全门代码及 5 项自动化测试；尚未开展真实视觉模型大样本准确率抽样 | 在 `.env` 填入阿里云百炼 API Key 后，按固定包装/菜品图片集抽样评测 |
| 6 人形成性用户研究、12 类障碍与局部替换操作负担对比 | #3（补充）、#5、#6 | 需要独立招募受试者、设计任务脚本与观察记录 | 确定受试者与伦理/隐私告知后按任务完成率与访谈记录开展 |
| 外部在线食品源 100 样例抽样、真实模型账单成本与 100 并发长稳压测 | #11 | 本地离线测试不含真实服务账单与托管服务器负载 | 部署至目标云环境并接入真实计费服务后采集账单与 P95 延迟 |
| 托管 PostgreSQL 迁移 `001`–`007` 与真实 Supabase Auth 端到端测试 | R-05、R-09 | 公网托管环境暂缓搭建 | 选定托管平台与数据库实例后执行全量迁移与双账号隔离实测 |

---

# 5. Progress toward the Production System（通向生产系统的进度与计划）

## 5.1 已完成能力 vs 生产级差距对照

| 领域维度 | 当前原型已完成与已验证部分 | 距离生产系统的主要差距 |
| --- | --- | --- |
| **核心领域与本地存储** | M0–M4 全部 7 个领域模块、SQLite WAL 迁移 `001`–`007`、重启读回、`263 passed` 全绿 | 托管 PostgreSQL 缺少完整 `001`–`006` 初始化迁移脚本及目标库端到端读写/删除验证（R-09） |
| **安全门与事务一致性** | 60 项食品安全用例零错误放行、单事务原子确认、幂等载荷校验、乐观锁、`ContextVar` 隔离、40 越权负例拦截 | 需补齐真实多实例分布式部署下的跨进程锁与网关限流；需验证过敏修改后对历史草稿的全面重估 |
| **前端界面与交互体验** | W01–W10 视觉风格落地、Vite 生产构建 905ms、5 条主路径 + 5 处 UI 细节 + 2 条异常恢复路径三轮浏览器复核全通过 | 移动端完整表单交互全量走查与 WCAG 无障碍测试待补（R-08、R-10） |
| **认证、隐私与合规治理** | 细粒度授权拦截、JSON 导出、确认删除级联清理主表与回执 | 当前默认 `demo` 模式；缺少 Supabase Auth 真实线上多用户登录态、HTTPS/CORS 生产配置、7/180 天定时清理与备份保留策略（R-05） |
| **外部食品源与多模态** | 40 条经官方 API 核验的 USDA 离线常见食品样例、上传图片识图接口（`vision.py` + 授权勾选 + 安全门，默认适配百炼 `qwen4-max`）、固液单位隔离与来源冲突框架 | 商业包装品牌与餐厅复合菜品未覆盖（R-02）；外部食品源覆盖率与真实视觉模型准确率待抽样评测（R-07） |
| **运维、监控与用户验证** | 结构化事件流、本地复现脚本 `tests/run_pocs.py` | 缺少真实服务账单观测、生产日志/告警监控、并发压测（#11）及 6 人形成性用户研究（#5/#6） |

## 5.2 通向生产系统的三阶段可行计划

```mermaid
flowchart LR
  P1["Phase 1: 短期原型收敛 (1 周)"] --> P2["Phase 2: 受控在线原型部署 (1-2 周)"] --> P3["Phase 3: 生产能力与用户实证扩展 (2-4 周)"]
```

### Phase 1：短期原型收敛与交付收口（约 1 周）
1. **推送代码与洁净环境复验**：将本轮 PoC 修复、40 条食品库扩充、ADR-001 与报告推送至 `dietlens_mvp` 远端仓库，并在干净环境中复验 README 运行命令。
2. **补齐移动端完整交互回归**：在已通过的 390×844 四页布局防溢出基础上，补齐移动端表单编辑、计划冲突替换及错误态完整走查（收敛 R-08、R-10）。
3. **补齐报告暂留章节**：由团队汇总完成第 6、8、9 章反思与成员分工核对。

### Phase 2：受控在线原型与托管数据验证（约 1–2 周）
1. **补齐托管 PostgreSQL 迁移**：为 `backend/dietlens_mvp/migrations/postgres/` 补全 `001`–`006` 基础 DDL 与 `007` 增量迁移，在目标数据库完成建表、写入、服务重启读回、并发计划确认及用户级联删除端到端验证（关闭 R-09）。
2. **上线真实认证与安全托管配置**：接入 Supabase Auth 真实 JWT 校验（禁用默认 `demo` 模式），配置独立静态前端站点、受限 `DIETLENS_WEB_ORIGIN` CORS 策略、HTTPS 与密钥管理，完成双真实账号跨用户隔离测试（关闭 R-05）。
3. **API 结构清理（按需）**：若线上部署引入认证中间件与健康检查导致 `backend/api_server.py` 维护复杂，按领域路由拆分为独立 Router 模块（评估 R-06）。

### Phase 3：食品数据扩充、多模态与生产级验证（约 2–4 周）
1. **食品数据源扩充与抽样评估**：引入合规、带版本与许可声明的日常食品目录并抽样评估在线数据源覆盖率与字段完整度（缓解 R-02、R-07）；按需接入授权控制下的食品标签/菜单图像解析管线。
2. **形成性用户研究**：招募 6 名目标用户完成计划局部替换操作负担对比、12 类障碍微行动交互与回顾卡片理解度测试，将结果回写至交互设计与长期偏好阈值规则。
3. **性能、成本与生命周期治理**：在受控托管环境采集真实模型调用账单（R-12），执行 20/100 并发非模型读写基准与长时间稳定性压测，并补充草稿 7 天自动过期清理与数据库备份恢复演练。

---

# 6. Agentic Development Reflection（Agentic 开发与 Harness 工程反思）

已有开发记录显示，Codex 参与了桌面交互重做以及对话和跨餐次反馈相关迭代。项目通过源码审查、Python 自动化测试、前端构建、浏览器操作记录和 PoC 故障注入检查改动。PoC 曾暴露事务分裂、幂等载荷和并发上下文等问题，修复后重新运行对应检查；这说明生成代码仍需通过具体场景验证。

项目中的 Harness 负责协调任务状态、工具调用、用户确认与恢复。其价值体现在将模型输出与正式写入之间建立可检查的步骤，例如幂等操作、版本检查和事务处理。模拟故障及本地回归提供了有限证据，不能替代真实用户研究或托管环境验证。团队需结合实际开发记录继续补充人工审查方式、迭代分工和效果。

---

# 7. Open Issues and Risks（未决问题与风险）

本章与项目实时风险台账 [docs/development/risks.md](../docs/development/risks.md) 保持一致，严格区分已关闭/基本缓解风险与当前开放风险。

## 7.1 本阶段已关闭的风险

| 编号 | 风险主题 | 当前状态 | 处置依据与证据 |
| --- | --- | --- | --- |
| **R-03** | 本轮新增交互浏览器复核与样式收敛 | **已关闭** | 三轮浏览器实测已通过 5 条主流程、5 处 UI 细节修复、40 条食品库核对及 2 条异常前端恢复路径 |
| **R-11** | 24 小时反馈窗口正式规则确认 | **已关闭** | 已于 2026-12-14 归档 [ADR-001](../docs/design/decisions/ADR-001-feedback-window-24h.md)（`Accepted`），并完成 `PoC-04` 与回顾页“窗口进行中”实测 |
| **R-13** | 补充过敏信息后的任务恢复核对边界 | **已关闭** | 2026-12-14 真实浏览器实测通过：过敏留空停止 → 补充“花生” → 新建任务预填餐次选项 → 二次核对后过滤候选且不自动采纳 |
| **R-14** | 任务响应候选副本落后于权威反馈存储 | **已关闭** | API 已合并选中行动权威记录；自动化回归与浏览器整页刷新重进实测均通过 |
| **R-15** | 作业二 11 项问题易被误解为 11 个独立 PoC | **已关闭** | 已收敛为 5 项本地可复现 PoC（26/26 通过）并单列未执行人工/托管项，证据边界清晰 |
| **R-04** | 服务重启后的 SQLite API 读回持久化 | **本地已关闭（在线开放）** | 本地 Uvicorn 重启读回已通过（2026-12-12）；后续在线部署仍须挂载持久卷或切换托管数据库 |

## 7.2 开放未决问题与剩余风险清单

| 编号 | 优先级 | 问题 / 风险描述 | 潜在影响 | 当前证据与缺口 | 计划缓解措施 |
| --- | --- | --- | --- | --- | --- |
| **R-05** | **高** | 在线部署、真实认证与生产 CORS/HTTPS 尚未端到端验证 | 原型当前仅限本地单机运行，无法支撑外部多用户在线访问 | 前端为独立 Vite 产物，后端默认 `demo` 模式与单一 `DIETLENS_WEB_ORIGIN` | Phase 2 选定托管平台，接入 Supabase Auth、HTTPS、持久存储并完成双账号隔离验证 |
| **R-09** | **高** | 托管 Postgres 初始化与逐餐/批次迁移尚未在线验证 | 切换到托管数据库时计划确认、多批次库存或用户删除可能失败 | SQLite 001–007 迁移已充分回归；Postgres 仅有适配器与 `007` 草案，未连目标库实测 | Phase 2 补全 Postgres 001–007 DDL，上线前在目标实例执行全量集成与删除测试 |
| **R-02** | **中** | 离线食品样例库不含商业包装品牌与外卖/食堂复合菜品 | 包装品牌食品与复合菜品仍需外部来源或用户手动核对 | 已由 4 条扩充至 **40 条** 经官方 USDA API 核验的常见基础食品并通过 `PoC-01` 与浏览器实测 | Phase 3 接入合规商业包装食品/菜单源并记录版本与许可 |
| **R-07** | **中** | 外部在线食品数据源覆盖率、时效性与字段可靠性未实测 | 开启联网模式后可能出现字段缺失、名称同名异品或响应不稳定 | 仅验证本地 40 条样例及规则层冲突检测；外部服务未做大样本抽样 | 选定合规在线食品源后开展抽样质量评估与超时降级测试 |
| **R-08 / R-10** | **中** | 移动端完整表单交互、无障碍及全量错误态浏览器覆盖不足 | 窄屏复杂表单编辑或屏幕阅读器体验可能与预期有偏差 | 390×844 四页防溢出、5 处样式细节与 2 条桌面异常路径已过；移动端完整交互及 WCAG 未测 | Phase 1 补齐移动端表单全流程走查，Phase 3 开展可访问性检查 |
| **R-12** | **中** | 多样自然语言口语提取与真实调用费用待核验 | 复杂口语提取可能遗漏约束；token 数无法直接换算真实账单费用 | 3 类合成输入结构校验与浏览器端 `manual_fallback` 故障降级均已实测通过；真实付费账单未采集 | Phase 3 基于服务商真实账单评估单次与月度成本，并扩充复杂口语样本 |
| **R-01** | **低** | 作业二全部细化概念与代码的逐项全量映射尚未完全封闭 | 个别未纳入本轮核心闭环的细化概念（如字段级 `FieldEvidence` 独立表、独立 `Proposal` 表）仍有简化 | 核心 M2/M3/M4 语义已落地并通过 5 项 PoC 回归 | 在后续迭代中按功能优先级逐步对齐或以 ADR 记录简化边界 |
| **R-06** | **低** | `backend/api_server.py` 集中承载配置、Schema 与约 30 个路由 | 随接口增长可能提升阅读与合并冲突成本 | 当前本地功能与 263 项回归运行正常 | 仅当后续多模块并行扩展受阻时再按领域拆分为 FastAPI Routers |

---

# 8. AI Tools Reflection（AI 工具反思）

可核实的工具包括用于开发的 Codex，以及原型可配置接入的文本和视觉模型。Codex 可协助阅读代码、实现交互和整理验证材料，但可能遗漏上下文或产生错误，因此需要检查差异并运行测试。文本模型可协助理解自然语言，存在超时、字段遗漏和错误理解；视觉模型可以提取图片中的可见信息，识别结果仍需人工核对。项目保留手动继续、确认和失败提示，以限制这些不确定性。

上述内容只覆盖当前记录能够支持的工具和使用方式。其他工具、实际贡献及团队体验待成员核实后补充；不得把预设效果写成实测结果。

---

# 9. Team Member Contributions（团队成员贡献）

> 本章暂留待补充（须由全体组员核对作业三期间各自真实负责的设计、开发、验证工作与贡献比例后统一填写，不直接沿用作业二比例）。
