# DietLens MVP

这是 DietLens 的纯代码开发仓库，包含后端、前端和自动化测试。正式需求、作业提交材料和历史过程文件保留在旧仓库；当前文档入口见 [`docs/README.md`](docs/README.md)，仓库协作规则见 [`AGENTS.md`](AGENTS.md)。

## 开发时同步文档

本项目采用“边开发、边沉淀证据”的方式准备作业三。每完成一个有明确目标的功能、设计讨论、PoC 或验证任务，都要在结束前检查并更新受影响的文档：

- 实现范围和验证状态：[`docs/development/status.md`](docs/development/status.md)
- 有意义的开发迭代：[`docs/development/worklog.md`](docs/development/worklog.md)
- 架构和领域模型：[`docs/design/`](docs/design/)
- 重要设计选择：[`docs/design/decisions/`](docs/design/decisions/)
- PoC 和工程验证：[`docs/evaluation/`](docs/evaluation/)
- 风险和后续计划：[`docs/development/risks.md`](docs/development/risks.md)、[`docs/development/roadmap.md`](docs/development/roadmap.md)
- 作业三九项成果：[`docs/submission/assignment-3.md`](docs/submission/assignment-3.md)

文档只记录已发生且可核实的事实。候选方案标记为 `Proposed`，未运行的测试或实验标记为未验证，不能用预期结果代替实际证据。具体触发规则和任务结束检查见 [`AGENTS.md`](AGENTS.md)。

纯代码仓库：后端、前端和自动化测试。产品需求与系统设计以旧仓库中已提交的作业一、作业二材料为准，本仓库不复制那些文档。

## 后端

先在仓库根目录安装依赖。SQLite 数据库文件夹会在首次启动时自动创建。

```powershell
python -m pip install -e ".[server,test]"
$env:DIETLENS_STORAGE = "sqlite"
$env:DIETLENS_AUTH_MODE = "demo"
$env:DIETLENS_DB = "data\local_demo.db"
python -m uvicorn backend.api_server:app --host 127.0.0.1 --port 8000
```

本地模式默认使用 SQLite 和包内 40 条 USDA 食品样例数据，不请求外部食品服务。需要联网查询 Open Food Facts 和中国疾控中心食物编码资料时，可在启动前设置 `$env:DIETLENS_FOOD_ONLINE_SOURCES = "true"`；网络来源不可用时，本地样例查询仍可使用。

### 今日饮食自由对话

首次配置时，把根目录的 `.env.example` 复制为 `.env`。已有 `.env` 时直接编辑该文件。示例使用同济接口的 `Qwen4-35B-A3B`，在本地填写 `DIETLENS_API_KEY` 后重启后端。使用其他兼容服务时，一并修改 `DIETLENS_MODEL_BASE_URL`、`DIETLENS_MODEL` 和 JSON 模式。

自由输入会把原话、最近最多六条对话及有关餐次信息发给文本模型。模型不可用时可保留原文重试，或手动选餐。试用时可以说“我去吃鸡蛋面了”，回到首页后点「补记这顿」。确认实际吃了什么后，用餐记录才会更新。

### 食物图片识别配置（可选，支持阿里云百炼 `qwen4-max`）

在本地 `.env` 填入独立的百炼密钥并重启后端，即可在“食品核对”页面上传包装配料表或菜品图片。

```env
DIETLENS_VISION_API_KEY=sk-你的百炼APIKey
DIETLENS_VISION_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
DIETLENS_VISION_MODEL=qwen4-max
DIETLENS_VISION_TIMEOUT=45
```

## 前端

```powershell
cd web
npm ci
npm run dev -- --host 127.0.0.1
```

浏览器打开 Vite 输出的本地地址（默认 `http://127.0.0.1:5173`）。前端默认代理到 `http://127.0.0.1:8000`，可在启动前通过环境变量 `DIETLENS_PROXY_TARGET` 指定后端地址。首次打开可跳过偏好设置，具体选餐时再确认过敏信息。

## 测试

```powershell
python -m pytest -q
cd web
npm run build
```
