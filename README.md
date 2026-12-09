# auto-analyze0

销售数据分析 Agent 平台。上传销售数据，自动完成「数据审查 → 清洗 → 可视化 → 分析叙事 → 预测」全流程，输出可追溯的分析报告、图表与产物文件。

- **技术栈**：Python 3.13 · Flask 3 · MySQL 8 · Vue 3 + Element Plus · 阿里百炼（OpenAI 兼容协议）
- **Agent 框架**：openai-agents，内置 7 个专职 Agent 与 10 个纯计算分析工具
- **部署形态**：单进程（Flask 托管 API 与前端构建产物），任务在进程内线程池执行
- **数据存储**：业务元数据与数据明细统一存 MySQL，原始上传文件仅作审计备份

---

## 功能特性

- **多 Agent 流水线**：环节之间上下文隔离，单环节失败不中断整体任务
- **三种运行形态**：完整流水线 / 单 Agent / 自然语言对话查询
- **数据集管理**：CSV / Excel 上传，字段画像与前 50 行预览，明文分页浏览
- **过程可观测**：环节级进度、耗时与错误全部落库，前端实时轮询展示
- **结果可下载**：分析报告、图表、清洗后数据统一归档，受保护下载
- **安全隔离**：JWT 登录，数据集与运行记录按用户隔离，上传白名单校验

---

## 架构

```text
Vue 3 SPA ──HTTP/JSON + JWT──▶ Flask API (waitress)
                                   │ SQLAlchemy
                                   ▼
                              MySQL 8
              users / datasets / dataset_rows / pipeline_runs
                                   ▲
                                   │ 创建任务后提交线程池
                     ThreadPoolExecutor(进程内,RUN_MAX_CONCURRENCY)
                                   │
                                   ▼
                     sales_agents(编排 + 工具 + 百炼大模型)
                                   │
                                   ▼
                     output/{charts,reports,cleaned}
```

流水线各环节：

| 环节 | Agent | 职责 |
|---|---|---|
| 数据审查 | data_reviewer | 画像数据质量，产出审查结论 |
| 数据清洗 | data_cleaner | 提出并执行清洗方案（去重/类型修正/缺失填充/离群截断） |
| 可视化 | visualizer | 生成整套业务图表 |
| 分析叙事 | data_analyst | 解读图表，撰写分析报告 |
| 预测 | forecaster | ARIMA / Holt-Winters 时间序列预测 |

每个 Agent 只接收「自己的任务 + 上游精简产物」，避免上下文随环节数膨胀；另提供编排 Agent 与对话 Agent，覆盖单次分析与自然语言问答场景。

---

## 快速开始

### 1. 环境要求

- Python **3.13**
- MySQL **8.x**
- Node.js 20+（仅构建前端时需要）

### 2. 安装与配置

```bat
cd D:\WorkSpace\auto-analyze0
py -3.13 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

copy .env.example .env
```

编辑 `.env`，至少填写：

```ini
MYSQL_HOST=127.0.0.1
MYSQL_USER=root
MYSQL_PASSWORD=你的数据库密码
MYSQL_DB=auto_analyze
ALIYUN_API_KEY=sk-xxx          # 阿里百炼 API Key
DEFAULT_LLM_MODEL=qwen-plus
```

创建数据库（表由应用自动创建）：

```sql
CREATE DATABASE auto_analyze DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

### 3. 初始化

```bat
flask --app run init-db       :: 建表
flask --app run seed-admin    :: 创建初始管理员
```

### 4. 构建前端

```bat
cd frontend
npm install
npm run build
cd ..
```

开发前端时可用 `npm run dev`（端口 5173，已配置 `/api` 代理到 5000），无需构建。

### 5. 启动

```bat
run_web.bat
:: 或开发模式：python run.py
```

打开 <http://127.0.0.1:5000>，使用管理员账号登录（默认账号见 `.env` 中 `ADMIN_USERNAME` / `ADMIN_PASSWORD`）。

### 6. 完成第一次分析

1. 在「数据集」页上传 CSV / Excel，或先执行 `python -m sales_agents.generate_sample_data` 生成示例数据再上传；
2. 在「仪表盘 → 新建流水线分析」中选择数据集与环节；
3. 运行详情页每 2 秒刷新进度，完成后查看分析报告、图表与产物文件。

---

## 目录结构

```text
auto-analyze0/
├─ app/                  # Flask 应用
│  ├─ api/               # auth / meta / datasets / runs / files
│  ├─ models/            # users / datasets / dataset_rows / pipeline_runs
│  ├─ runner.py          # 进程内任务执行器（线程池）
│  ├─ storage.py         # 上传解析与明细入库
│  └─ cli.py             # init-db / seed-admin / create-user
├─ sales_agents/         # 7 个 Agent、编排、工具、结构化输出、百炼工厂
├─ frontend/             # Vue 3 SPA（Vite + TypeScript）
├─ data_layer.py         # DataFrame ↔ MySQL 行数据编解码
├─ scripts/              # schema_mysql.sql 参考建表脚本
├─ tests/                # pytest（API + 工具层）
├─ config.py             # 环境变量集中配置
├─ run.py / wsgi.py      # 开发 / 生产入口
└─ Dockerfile / docker-compose.yml
```

---

## 任务执行模型

任务由 Web 进程内的线程池执行，接口毫秒级返回，前端通过轮询获取进度。

| 机制 | 说明 |
|---|---|
| 提交 | `POST /api/runs` 落库（pending）后提交线程池 |
| 并发 | `RUN_MAX_CONCURRENCY`（默认 2），超出的任务排队等待，状态保持 pending |
| 进度 | 每完成一个环节写入 `stages_json`，`GET /api/runs/<id>` 实时返回 |
| 取消 | pending 直接置 cancelled；running 置 `cancel_requested`，执行线程在环节边界优雅中止 |
| 失败 | 任务置 failed 并记录错误；Agent 层另有超时与指数退避重试 |
| 重启 | 进程启动时把残留 pending/running 标记为 failed，重跑即可恢复 |

> 该模型适合单机低并发场景。如需多机扩展或跨重启续跑，可在此基础上替换为外部队列（仅需改动 `app/runner.py`，接口层不受影响）。

---

## API

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/auth/login` | 登录，返回 JWT（默认 12 小时） |
| GET | `/api/auth/me` | 当前用户信息 |
| GET | `/api/meta/agents` | Agent 注册表与流水线顺序 |
| GET | `/api/meta/models` | 可用模型候选 |
| POST | `/api/datasets` | 上传数据（csv / xlsx / xls，≤50MB） |
| GET | `/api/datasets` | 我的数据集 |
| GET | `/api/datasets/<id>/preview` | 字段画像 + 前 50 行 |
| GET | `/api/datasets/<id>/rows` | 明细行分页读取 |
| POST | `/api/runs` | 发起运行（pipeline / agent / query） |
| GET | `/api/runs` | 运行历史（分页 + 条件过滤） |
| GET | `/api/runs/<id>` | 运行详情（进度 / 环节 / 结果 / 产物） |
| POST | `/api/runs/<id>/cancel` | 取消任务 |
| GET | `/api/files/<kind>/<name>` | 产物下载（charts / reports / cleaned） |

发起运行示例：

```json
{
  "kind": "pipeline",
  "dataset_id": 1,
  "model": "qwen-plus",
  "stages": ["data_reviewer", "data_cleaner", "visualizer", "data_analyst", "forecaster"]
}
```

`kind` 取值说明：`pipeline` 跑完整流水线；`agent` 单跑一个环节（`stage_name`）；`query` 自然语言问答（`question`，可附带会话 `history`）。

---

## 数据库

四张表，参考 DDL 见 `scripts/schema_mysql.sql`，日常建表使用 `flask --app run init-db`。

| 表 | 用途 |
|---|---|
| `users` | 用户与权限（scrypt 密码哈希、管理员标记） |
| `datasets` | 数据集元数据（行数、列名、内容版本哈希） |
| `dataset_rows` | 数据明细，每行一条 JSON，`(dataset_id, row_index)` 复合索引 |
| `pipeline_runs` | 运行记录与结果（状态机、环节进度、产物、取消标记） |

设计要点：

- 上传时解析后按 1000 行/批写入 `dataset_rows`，分析与预览统一从该表还原；
- 原始文件备份在 `output/uploads/`，仅作审计，不作为分析数据源；
- 数十万行以上的文件入库耗时明显增加，建议控制单次上传规模。

---

## 测试

```bat
.venv\Scripts\activate
pytest
```

- `tests/test_api.py`：登录鉴权、上传入库、跨用户隔离、运行创建/取消/校验、分页；
- `tests/test_tools.py`：工具层纯计算（KPI、分组统计、预测降级、元数据列），不调用大模型；
- 测试使用内存 SQLite，不需要 MySQL 与 API Key；测试模式下线程池不执行真实任务。

---

## Docker 部署

```bat
copy .env.example .env
:: 编辑 .env，填写 ALIYUN_API_KEY
docker compose up -d --build
```

包含 `mysql`（8.4）与 `web`（waitress，启动时自动建表并创建管理员）两个服务，数据卷挂载 `./output` 与 `./data`。

---

## 配置项

| 变量 | 默认 | 说明 |
|---|---|---|
| `DATABASE_URL` / `MYSQL_*` | — | 数据库连接（`DATABASE_URL` 优先） |
| `FLASK_SECRET_KEY` / `JWT_SECRET_KEY` | 开发默认值 | 生产环境必须修改 |
| `JWT_EXPIRES_HOURS` | 12 | 登录有效期 |
| `ALIYUN_API_KEY` / `ALIYUN_BASE_URL` | — / DashScope 兼容端点 | 百炼接入配置 |
| `DEFAULT_LLM_MODEL` | qwen-plus | 默认模型 |
| `AGENT_MAX_RETRIES` / `AGENT_TIMEOUT_SECONDS` / `AGENT_MAX_CONCURRENCY` | 2 / 180 / 2 | Agent 重试、超时与并发 |
| `AGENT_RETRY_BACKOFF_SECONDS` | 1.0 | 重试退避基数 |
| `RUN_MAX_CONCURRENCY` | 2 | 任务线程池并发上限 |
| `MAX_UPLOAD_MB` | 50 | 上传大小上限 |
| `ADMIN_USERNAME` / `ADMIN_PASSWORD` | admin / admin123 | 初始管理员 |

---

## 错误排查

| 现象 | 排查方向 |
|---|---|
| 运行详情页顶部红色横幅 | 整体失败原因，`run.error` 前 300 字 |
| 时间线中某个环节标红 | 环节级失败，展开描述或调用 `GET /api/runs/<id>` 查看完整错误 |
| 任务一直 pending | 线程池已满（默认 2 并发），调大 `RUN_MAX_CONCURRENCY` |
| 报错「缺少阿里百炼 API Key」 | `.env` 中 `ALIYUN_API_KEY` 未配置或未生效 |
| 报错「Agent 执行超过 180s」 | 模型响应过慢，调大 `AGENT_TIMEOUT_SECONDS` 或改用更快的模型 |
| 整条任务 failed 且 error 含 `pymysql` | 数据库连接或权限问题，检查 `MYSQL_*` 配置 |
| 服务重启后任务变为 failed | 进程内执行的预期行为（任务中断），重新发起即可 |
| 前端页面 404 或空白 | `frontend/dist` 缺失，执行 `npm run build` |

数据库层面可直接查询错误：

```sql
SELECT id, status, LEFT(error, 300) AS err, created_at
FROM pipeline_runs
WHERE status = 'failed'
ORDER BY created_at DESC
LIMIT 20;

SELECT id, status, JSON_PRETTY(stages_json)
FROM pipeline_runs
WHERE id = ?;
```

---

## 安全说明

- 密码使用 werkzeug scrypt 哈希；登录失败不区分「用户不存在」与「密码错误」；
- JWT 无状态鉴权，默认 12 小时过期；文件下载支持 `?token=` 以兼容 `<img>` 等场景；
- 数据集与运行记录按 `owner_id` 强制隔离；文件下载额外做路径穿越防护；
- 上传仅允许白名单扩展名，UUID 重命名落盘，限制文件大小；
- 生产部署请修改 `FLASK_SECRET_KEY` / `JWT_SECRET_KEY` 与初始管理员密码，并启用 HTTPS。
