# DietLens 项目整体审查

- 审查日期：2026-12-11
- 范围：作业一正式 SRS、作业二正式系统设计报告及附件、作业三官方要求、新仓库源码/配置/测试和项目文档。
- 本文是开发前基线审查，不修改需求、不接受新设计、不决定保留或重写范围。

## 结论摘要

项目目前拥有：一份较完整的需求基线、一份细化业务边界和交互的初始设计、一套真实的 Python 后端与 React 前端原型，以及覆盖若干关键不变量的自动化测试。当前代码不是空壳，已有高价值领域逻辑可供迭代；但它也未实现作业二所有关键语义，尤其在计划激活、库存模型、食品图文与菜单处理、托管 Postgres 交付方面存在差距。

作业二的设计足以指导第一轮实现和 PoC，但不足以直接代表已验证的最终设计。当前真正的前置事项是团队确定作业三原型/部署边界，审定计划和库存的最小业务语义，并稳定测试运行条件。其余差距可以随着纵向开发切片逐步处理。不要把目前的 SQLite 原型描述为生产系统，也不要因存在 Postgres/Auth 代码便宣称托管部署已验证。

## 1. 产品与需求

### 定位、用户与价值

SRS 将 DietLens 定义为“基于 Web Agent 的个人饮食管理与微习惯干预系统”，目标用户为希望管理日常饮食的成年人，覆盖食堂、外卖、居家及工作学习场景（SRS §2.1–2.3）。核心价值是复用已确认的预算、偏好、硬约束和授权，将食品选择、计划准备、实际记录与低负担微行动连接起来，同时让来源、未知和状态变化可追溯；产品不应以单次识别准确率或健康改善作未经验证的承诺（SRS §3.2–3.3）。北极星指标是每周用户自述已完成的去重微行动数，反馈覆盖率独立报告（SRS §2.2、§3.4）。

```text
确认的目标/约束/授权
  → 食品与菜单核对 → 候选/计划 → 清单和库存准备
  → 用户实际选择及餐食自述
  → 当前情境下的微行动提案
  → 用户采纳/修改/跳过 → 后续执行自述
  → 有来源、分母和未知范围的阶段回顾
  → 用户确认后进入下一任务
```

这条闭环由若干不可混同的事实构成：计划不等于实际摄入，清单勾选不等于库存入库，候选不等于采纳，采纳不等于完成，无反馈不等于失败（SRS §2.3–2.4、§3.3–3.5、FR-020）。

### 功能范围和非功能约束

14 个用例覆盖档案/情境/隐私（UC-01、12、13）、食品识别/比较/菜单（UC-02–04）、计划/清单/库存（UC-05、06、14）、实际记录/回顾（UC-07、08）、微行动/反馈（UC-09、10）及恢复（UC-11）。FR-001–020 把这些用例落实为约束复用、未知拦截、用户确认、来源/单位、写入恢复和状态分离规则（SRS §5.3–5.5）。

26 项 NFR 可分为可用性与反馈负担（001–002）、性能/超时/故障恢复（003–004、016–018、026）、状态/数值/统计正确性（005、008、015、022–025）、食品字段质量和约束安全（006–007）、成本与 Harness 边界（009–010、020）、授权/访问/数据生命周期/审计（011–014、019）、可访问性（021）。目标包括 6 人至少 5 人完成任务、20 并发非模型读写 P95≤2 秒、固定状态/安全/换算用例、100 个食品样例和 100 并发压力验证（SRS §7.1–7.5）。这些是生产验收目标；作业三原型应由团队确认合理范围，不能把未执行项目写为完成。

## 2. 作业二设计资产与合理性

| 资产 | 正式报告证据 | 审查结论 |
| --- | --- | --- |
| 架构 | §3.1、§3.4、图 3-1/3-3 | 模块化单体、React/Vite、FastAPI、Harness、领域服务、SQLite 演示及 Postgres/Supabase 目标足够指导原型。托管迁移、慢调用隔离和运维仍待验证。 |
| 领域模型 | §2.2、图 2-2/2-2A | ProfileVersion、FieldEvidence、PlanVersion、ActiveMealSlotRef、ShoppingList、InventoryItem、MealRecord、Action、Review、Task 的边界和关系较具体。关键并发、历史时点和来源算法需用固定案例验证。 |
| 食品证据 | §2.3、图 2-3、§3.2 | 按身份、字段来源、未知/冲突、安全、价格和营养可计算性分开判断，并按浏览/记录/推荐用途处理，原则具体、可测试。实际数据覆盖和时效仍有限。 |
| 微行动和回顾 | §2.4、§2.6、§3.2.2 | 提案与正式行动、决定与反馈、未知与迟到修正、来源快照、反馈窗口和统计分母已有细则。不同时间归属的指标不可混算；实现中的事件和统计粒度仍需核验。 |
| 计划、库存、清单、实际记录 | §2.5、§3.3、图 2-5 | 涵盖计划版本与当前餐次映射、局部替换、备选计划、库存有效期和未知、跨计划分配、清单手动调整、餐食历史来源。它们高度具体，但也是目前实现落差最大的模型。 |
| API/工具契约 | §3.2 | 给出 profile/food/plan/shopping/inventory/meal/action/review 操作及确认边界，适合指导领域服务；尚非完整 HTTP schema/OpenAPI 路由规范。 |
| 数据库和一致性 | §2.2、§3.3 | 事务、版本、operationKey、回执和当前餐次唯一约束足以指导实现原则；托管数据库 DDL、迁移和跨存储契约证据不足。 |
| UI/UX | §5、图 5-1 至 5-6、十页原型 | 入口、待确认、失败、空态、恢复、隐私和可访问性目标具体；部分页面状态及不同入口间恢复可继续通过用户任务迭代。 |
| 验证计划 | §6，报告页 40–41 | 食品安全、计划/库存、行动统计、回顾理解、恢复、权限、成本和负载列有场景及标准，是 PoC 候选库，不是已完成结果。 |

合理且应先保留的原则：关键资料未知时拦截受影响推荐；模型不直接写权威业务数据；重要业务操作由用户确认；未知不当零；计划、实际记录与反馈各自保存；来源可见；外部故障有手工路径。这些规则在 SRS、作业二报告和现有测试间相互支持。

尚需独立讨论的设计点：

1. **计划版本与餐次激活**：A2 允许备选计划和逐餐替换，以 `ActiveMealSlotRef` 维护唯一当前映射及历史区间；代码按日期重叠整体替代/拒绝。两者业务粒度不同。
2. **库存/清单深度**：A2 支持数量未知、过期批次、定性余量、单计划进度与跨计划只读采购建议；当前数据模型简单得多。需决定本次原型的承诺边界。
3. **部署对象与隐私责任**：本地展示、受控小组试用、公开在线产品对认证、数据保留、备份和运维要求不同。
4. **回顾范围**：SRS 定义了用户确认的预期餐次、营养字段覆盖、不同时间窗口和 40%/70% 显示档位；当前回顾虽有授权、期间与部分汇总，但还需逐项比对定义。
5. **食品数据及图像**：A2 明确图像字段需授权后提取且仍待核对；当前食品查询源不提供菜单实时价格或完整图像解析。
6. **食品来源冲突匹配**：`food.py:source_conflicts` 以归一化名称或 source_id 分组后比较字段；名称相同不等于同一品牌/规格。该逻辑可用于提示，但不能单独证明商品身份，需明确匹配键和冲突适用范围。

这些是明确的设计/实现差异和未验证项，当前证据不足以断言整个设计有缺陷，也不足以默许代码设计覆盖正式报告。

## 3. 当前实现和复用价值

### 源码结构

- [`backend/api_server.py`](../backend/api_server.py)：请求模型、约 30 个路由、身份检查、FastAPI/CORS、存储选择及服务装配集中在一个入口模块。
- [`harness.py`](../backend/dietlens_mvp/harness.py)：有限状态、工具 allowlist、确认门、事件、操作回执及模型/工具预算；[`agent.py`](../backend/dietlens_mvp/agent.py) 提供调用外观。
- 领域服务：档案 `profile_workflow.py`，食品 `food.py`/`sources.py`，计划/库存 `planning.py`，餐食 `meal_records.py`，回顾 `comprehensive_review.py`，另有 reminders/preferences/portability。
- 存储：[`store.py`](../backend/dietlens_mvp/store.py) 含 InMemoryStore/SQLiteStore 和六个 SQLite migrations；[`postgres_store.py`](../backend/dietlens_mvp/postgres_store.py) 实现 Postgres repository。
- 前端：`web/src/App.tsx`、Food/Plan/Inventory/MealJournal/Settings/Workbench 等页面、`web/src/lib/api.ts`；Vite 开发代理把 `/api` 转发至 8000。
- 自动化测试：17 个 Python 测试文件，覆盖状态/回执、食品规则、计划库存、记录、档案授权、API 归属、提醒、回顾、provider 和 proxy tunnel。

### 复用结论

**高价值可复用：**SQLite repository/迁移/事务、档案预览确认和版本冲突、Harness 状态/工具权限/回执、计划草稿与清单计算、库存同单位差额、餐食记录预览/确认/修正/删除、食品证据 assessment、回顾的基本时间线和未知呈现、API 资源归属、React 工作台组件及围绕这些行为写的测试。

**需先验证再决定：**PostgresStore、Supabase Auth、在线食品源、模型 Provider/Router、跨页面草稿恢复和复杂复合任务。接口或测试存在不能代替真实环境集成证据。

**可能需要扩展或替换的边界：**`Plan`/`InventoryItem`/`ShoppingListItem` 的语义、Proposal 与候选变更事件、回顾的统计证据模型、菜单/图像解析、Postgres schema 交付。保留可复用模块同时重设个别领域对象是可行选项；不应预设全量重写或原样保留。

## 4. 需求、设计与代码映射

| 需求 | 正式依据 | 实现证据 | 状态与解释 |
| --- | --- | --- | --- |
| UC-01/12、FR-001–003 档案/约束复用与未知拦截 | SRS §5.5；A2 §2.3/§3.2 | `profile_workflow.py`、`tools.py`、`food.py:assess_record/search_result`；`test_profiles.py`、`test_food.py` | **部分实现，原则符合**：确认/版本/授权/未知拦截有测试；所有下游草稿在限制变化后重新评估尚未证明。 |
| UC-02、FR-012 图文识别和字段核对 | SRS AT-12；A2 §2.3.1/§3.4 | `sources.py`、`FoodScreen.tsx`；无图像提取 API | **完整图像识别尚未实现**：食品搜索和资料展示不等于从图片提取字段。 |
| UC-03/04、FR-015/016 比较和菜单推荐 | SRS AT-15/16；A2 §2.3 | `food.py:compare_nutrient/assess_record`、`sources.py`、`/api/foods/search`；`test_food.py` | **部分实现**：未知、单位和安全判断有测试；端到端菜单解析、整餐总价、供应核验未见证据。 |
| UC-05、FR-017/020 计划与激活 | SRS AT-17/20；A2 §2.5/§3.3 | `models.py:Plan/PlanItem`、`planning.py`；`test_planning.py` | **部分实现且模型差异实质**：1/7 天、确认、同范围替代、部分重叠拒绝有测试；无独立 ActiveMealSlotRef、逐餐生效区间和局部替换。 |
| UC-06/14、FR-018/019 清单和库存 | SRS AT-18/19；A2 §2.5 | `planning.py`、`models.py:ShoppingListItem/InventoryItem`；`test_planning.py` | **部分实现，模型简化**：同食材/单位汇总、差额、不自动扣库和版本编辑有测试；清单 `purchased` 以数值表示，缺少独立 prepared 状态、过期批次/未知库存及跨计划共享模拟。 |
| UC-07、FR-014/020 实际餐食 | SRS AT-14；A2 §2.5 | `meal_records.py`、`MealRecord`；`test_meal_records.py`、`test_api_access.py` | **部分实现，关键分离符合**：用户自述、未知份量、版本更新、删除和计划预填不等于记录有测试；精确历史 PlanVersion 来源仍需核对。 |
| UC-09/10、FR-004–008 微行动与反馈 | SRS AT-04–08/23；A2 §2.4 | `Harness`、`Action`、`tools.py`、`reminders.py`；`test_mvp.py`、`test_foundation.py`、`test_reminders.py` | **部分实现，纵向闭环有复用价值**：候选/采纳/反馈/幂等/修正存在；缺少 A2 Proposal、稳定 candidateKey、精简切换事件及完整按执行日统计的证据。 |
| UC-08、FR-009 综合回顾 | SRS §2.2/§3.4/AT-09；A2 §2.6 | `comprehensive_review.py:ComprehensiveReviewService.generate/_execution_as_of`；`test_comprehensive_review.py` | **存在直接指标偏离，其他部分实现**：当前 `north_star` 是餐食记录数，而 SRS 北极星是按用户自述执行日期归周的去重微行动完成数；服务按 `action.created_at` 选期间行动，且模型没有独立 `performed_at`。期间冻结测试通过，但不能证明执行日期归周符合 SRS。营养覆盖目前对记录标 unknown，尚未使用真实字段级营养来源。 |
| UC-11、FR-010/013 恢复和故障手动路径 | SRS AT-10/13；A2 §3.2–3.3 | Harness 事件/回执、SQLite；`test_foundation.py`、`test_api_access.py` | **部分实现**：业务任务重试/回执恢复有测试；草稿 7 天清理、所有确定性页面草稿语义与外部故障 UI 未验证。前端 `useSessionDraft.ts` 用 sessionStorage/内存，标签页会话不等于服务端持久恢复。 |
| UC-13、FR-011 授权、导出和删除 | SRS NFR-013/014；A2 §3.3 | `profile_workflow.py`、`portability.py`、store delete；`test_profiles.py`、`test_portability.py` | **部分实现**：授权版本、导出和显式确认的立即删除有测试；图片外传链、24 小时处理、7/180 天到期清理及备份期限没有实现证据。 |
| NFR-012 认证归属 | SRS NFR-012；A2 §3.4 | `auth.py`、`api_server.py:authenticated_user`；`test_auth.py`、`test_api_access.py` | **演示逻辑存在，生产未验证**：token subject 与资源归属有模拟测试；默认模式为 `demo`，没有真实双账户部署/TLS 证据。 |
| NFR 性能/压力/无障碍/成本/安全固定集 | SRS §7；A2 §6 | 单元测试覆盖部分确定性规则 | **证据不足**：没有当前 Web build、浏览器、20/100 并发、WCAG、食品留出集或成本观测结果。 |

## 5. 真正阻碍开发的事项

### 开始相关工作前应先明确

1. **原型和部署目标**：`DIETLENS_AUTH_MODE` 默认 `demo`。若在线共享，需决定认证、数据库、用户边界及能否使用真实用户数据。
2. **计划/库存最小语义**：在继续扩展计划—清单—库存—记录链之前，确认近期是否实现 ActiveMealSlotRef、逐餐替换、有效期批次、未知库存和跨计划采购。否则后续 API 与数据迁移可能沿着不兼容假设继续扩散。
3. **回顾指标语义**：在开展回顾开发前，先决定如何保存并校验执行自述日期及修正历史，并按 SRS 复核北极星指标、反馈窗口指标和时区归周。现有实现与 SRS 的北极星定义直接不符。
4. **数据库可部署性**：本仓库 PostgresStore 需要 profiles/tasks/actions/events/plans 等表，但新仓库 migrations 只有 SQLite SQL，没有 Postgres DDL。旧仓库的 `supabase/migrations/` 未迁入；目前 Postgres 环境尚无本仓库可复现初始化流程。
5. **测试基线稳定性**：主测试运行使用 Python 3.13.5、pytest 8.3.4、FastAPI 0.162.0、`PYTHONUTF8=1`：`227 passed, 1 failed`。唯一失败是 `tests/test_proxy_tunnel.py::test_non_200_connect_is_not_forwarded`，Windows socket 在预期 EOF 断言处抛 `ConnectionAbortedError [WinError 10053]`。默认 Windows locale 还曾使 `harness_replays.json` 两个参数用例出现 GBK 解码错误；UTF-8 下这两个通过。需在稳定运行环境复测代理测试，且为跨平台测试固定 UTF-8，不把本次测试结果称作全绿。

### 可以逐步解决

- 按选定范围把 SRS FR/AT/NFR、A2 概念、API、代码和测试做轻量映射，不重写 SRS。
- 继续复用已有 profile、Harness、食品 assessment、计划/清单、记录、回顾等纵向逻辑；涉及领域语义时先补场景和决策记录。
- 从 A2 §6 选 1–3 个高风险、可在课程时间内完成的 PoC，形成实测数据、结论和设计影响。
- 在团队确认托管部署后再增加 Postgres DDL、Auth、迁移/回滚、备份和真实集成测试。
- 无障碍、性能、食品来源质量、Agentic 反思与贡献记录在对应迭代中积累；未测项目维持未验证。

## 6. 作业三差距

| 官方成果 | 已有 | 尚缺 |
| --- | --- | --- |
| 1 Summary | SRS、A2 报告、原型源码、本审查 | Part III 的开发学习、最终设计演化和状态总结。 |
| 2 Refined Design | A2 架构/领域/交互基线，当前设计入口 | 团队接受的更新设计、匹配代码的图、ADR、真实变更记录。 |
| 3 Prototype and PoC | 前后端原型和本地运行说明 | 干净环境/端到端验证、部署地址（如有）、覆盖/未覆盖说明和 PoC。 |
| 4 PoC Evaluation | A2 §6 预设验证问题 | 实际方法、数据结果、分析和设计影响。 |
| 5 Progress toward Production | 代码和初版 status/roadmap | 团队目标范围、完成证据、未完成工作和可行计划。 |
| 6 Agentic Development Reflection | A1/A2 对早期 AI 使用的反思、当前工作日志 | 第三次作业代码/实验迭代、AI 审查与验证、成败和 Harness 经验。 |
| 7 Open Issues and Risks | A2 风险表、当前 risks、本审查 | 团队排序、处理行动和最终剩余风险。 |
| 8 AI Tools Reflection | A1/A2 早期记录 | Part III 实际工具使用、优势/局限和质量判断。 |
| 9 Team Member Contributions | A1/A2 已提交贡献记录 | 第三次作业实际分工与贡献，必须由团队核实。 |

官方展示要求为第 15/16 周、12 分钟含问答；slides/demo video 场次前上传 Canvas；最终截止 2027-01-01 19:00，反馈和问答需纳入最终材料（Assignment 3 §2、§4）。

## 7. 待团队讨论的问题

### P0：原型部署面向谁？

背景：当前 SQLite 可本地演示，云存储/Auth 尚未集成验证，默认是 demo 模式。

- **A. 本地课堂演示**：最省时间，使用合成/示例数据；不承诺多用户共享和生产安全。
- **B. 受控在线原型**：需要真实认证、托管数据库、HTTPS、密钥管理和基本备份/删除说明；可供组员或小范围试用，增加部署验证工作。
- **C. 生产式目标**：还需运维、监控、压力和完整生命周期；成本最高，应先确认课程价值。

### P0：采用什么计划激活和替换语义？

背景：A2 按餐次映射版本，现代码按日期范围整体 supersede/reject。

- **A. 实现 A2 的 ActiveMealSlotRef**：支持局部替换和历史时点，语义完整，开发与迁移较多。
- **B. 保留整体计划范围冲突**：复用现有实现、工作量小；需正式说明删减/变更，部分 A2 用例不覆盖。
- **C. 先只支持单一计划**：最小化版本复杂度；缩小原型范围，需解释计划历史限制。

### P0：库存/清单达到什么粒度？

背景：当前数值库存和同单位差额简单可用；A2 还定义有效期、未知量、定性余量、已购/已准备和跨计划分配。

- **A. 限定简化版**：只承诺数值、同单位、单计划，最快做稳定演示。
- **B. 扩展批次及独立状态**：更贴合设计，需改模型、UI、迁移和固定测试。
- **C. 暂不交付库存闭环**：集中力量验证其他主路径，需在交付物中明确未覆盖。

### P1：先做哪个 PoC？

选项可从食品未知/冲突安全拦截、计划重叠/库存差额、回顾来源与分母理解、失败恢复/重复提交中选。判断依据应是风险、能否取得数据以及课程剩余时间，不追求实验数量。

### P1：食品资料采用什么演示策略？

背景：Open Food Facts 主要是包装食品；本地 CDC 编码表不是餐馆菜单/价格数据库，且新仓库未含数据文件；图片解析尚无 API。

- **A. 固定人工核验样例**：稳定、易评估，但不代表在线覆盖。
- **B. 连接在线 API**：真实集成，受网络、字段缺失、时效和覆盖影响。
- **C. 增加授权图像提取**：贴近图文需求，但引入隐私、费用和准确率验证。

### P1：作业三是否要求 Postgres/Supabase 托管？

- **A. SQLite 完成本地原型**：路径最清楚，跨实例共享/并发能力有限。
- **B. 托管 Postgres**：需要补新仓库 schema、配置、集成测试和备份策略。
- **C. 先做双存储契约验证再定**：降低适配风险，但部署开始更晚。

## 8. 资料和证据边界

实际读取：作业一 SRS 53 页（2026-10-22）；作业二正式报告 48 页（2026-11-18）；作业三官方要求 2 页；作业二目录内 PlantUML/DOT 架构、恢复、领域图源及 UI HTML/PNG 附件。历史中间稿没有用作权威依据。

静态源码阅读涉及 API、models、Harness、services、SQLite/Postgres stores、migrations、React 页面和测试。Python 测试在 Windows 上运行；本次未运行 Web build、浏览器、Postgres/Supabase、外部食品 API、压力/无障碍测试或用户研究。没有真实部署地址、Postgres 连接和用户研究数据，相关能力保持未验证。

关键代码证据：

- API/认证：[api_server.py](../backend/api_server.py)、[auth.py](../backend/dietlens_mvp/auth.py)
- 模型/Harness：[models.py](../backend/dietlens_mvp/models.py)、[harness.py](../backend/dietlens_mvp/harness.py)、[registry.py](../backend/dietlens_mvp/registry.py)
- 业务：[planning.py](../backend/dietlens_mvp/planning.py)、[meal_records.py](../backend/dietlens_mvp/meal_records.py)、[food.py](../backend/dietlens_mvp/food.py)、[sources.py](../backend/dietlens_mvp/sources.py)、[comprehensive_review.py](../backend/dietlens_mvp/comprehensive_review.py)
- 存储：[store.py](../backend/dietlens_mvp/store.py)、[postgres_store.py](../backend/dietlens_mvp/postgres_store.py)、`backend/dietlens_mvp/migrations/`
- 测试：`tests/test_foundation.py`、`test_food.py`、`test_planning.py`、`test_meal_records.py`、`test_profiles.py`、`test_comprehensive_review.py`、`test_api_access.py`、`test_portability.py`、`test_proxy_tunnel.py`
