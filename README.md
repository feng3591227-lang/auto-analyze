# auto-analyze0

销售数据分析 Agent 平台 —— 基于 `D:\WorkSpace\auto-analyze` 重构的 Flask + MySQL 版本。

- **技术栈**:Python 3.13.3 · Flask 3 · MySQL 8 · Vue 3(SPA)· 阿里百炼(OpenAI 兼容协议)
- **Agent 核心**:openai-agents SDK + 7 个专职 Agent + 10 个纯计算分析工具
- **任务执行**:Web 进程内线程池(单进程部署,无独立 worker、无 Redis / Celery)
- **数据存储**:明细行全部入 MySQL(`dataset_rows` 表),原始文件仅作审计备份
- **前后端分离**:Vue 3 + Element Plus + Vite,构建产物由 Flask 托管

---

## 一、架构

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
                     sales_agents(编排 + 工具 + 百炼 LLM)
                                   │
                                   ▼
                     output/{charts,reports,cleaned}
```

### 流水线(与原项目一致)

`数据审查 → 数据清洗 → 可视化 → 分析叙事 → 预测`

- 每个 Agent 只接收"自己的任务 + 上游精简产物"(上下文隔离,防 token 爆炸);
- 单环节失败不中断整条流水线,失败信息落入 `stages_json`;
- 支持超时、指数退避重试、协作式取消(环节边界检查);
- 三种运行形态:`kind = pipeline | agent | query` 共用一张 `pipeline_runs` 表。

---

## 二、快速开始(本地开发)

### 1. 环境要求

- Python **3.13.3**(`py -3.13 --version` 确认)
- MySQL **8.x**
- Node.js 20+(仅构建前端时需要)

### 2. 安装

```bat
cd D:\WorkSpace\auto-analyze0
py -3.13 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

copy .env.example .env
```

编辑 `.env`,至少配置:

```ini
MYSQL_HOST=127.0.0.1
MYSQL_USER=root
MYSQL_PASSWORD=你的密码
MYSQL_DB=auto_analyze
ALIYUN_API_KEY=sk-xxx          # 阿里百炼 API Key
DEFAULT_LLM_MODEL=qwen-plus
```

并手工创建数据库(表由应用自动创建):

```sql
CREATE DATABASE auto_analyze DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

### 3. 初始化

```bat
flask --app run init-db       :: 建表(users / datasets / dataset_rows / pipeline_runs)
flask --app run seed-admin    :: 创建初始管理员(.env 中 ADMIN_USERNAME/ADMIN_PASSWORD)
```

### 4. 构建前端

```bat
cd frontend
npm install
npm run build
cd ..
```

> 开发模式:`npm run dev`(端口 5173,已配置 `/api` 代理到 5000),无需构建。

### 5. 启动(单进程,一个窗口即可)

```bat
run_web.bat                      :: 生产(waitress,127.0.0.1:5000)
:: 或开发模式:python run.py
```

浏览器打开 <http://127.0.0.1:5000>,用管理员账号登录。

> v3 起不再需要启动 worker:任务由 Web 进程内线程池直接执行。

### 6. 跑通第一条流水线

1. 「数据集」页上传 CSV/Excel(或先 `python -m sales_agents.generate_sample_data` 生成示例数据再上传);
2. 「仪表盘 → 新建流水线分析」选择数据集与环节;
3. 进入运行详情页:环节进度 2s 轮询刷新,完成后可查看分析报告、图表画廊与产物下载。

---

## 三、任务执行模型(v3:进程内线程池)

| 机制 | 实现 |
|---|---|
| 提交 | `POST /api/runs` 落库(status=pending)后立即提交 `ThreadPoolExecutor` |
| 并发 | `RUN_MAX_CONCURRENCY`(默认 2);超出上限的任务在线程池中等待,状态保持 pending |
| 进度 | 每完成一个环节写 `stages_json`,前端轮询 `GET /api/runs/<id>` |
| 取消 | pending 直接置 cancelled;running 置 `cancel_requested`,执行线程在环节边界优雅中止 |
| 失败 | 整条任务置 failed 并记录 `error`;Agent 层仍有超时与指数退避重试 |
| 重启 | 进程内执行无法跨进程恢复:启动时把残留 pending/running 统一标记为 failed |
| 扩展 | 单机多核可调大 `RUN_MAX_CONCURRENCY`;需要多机/持久队列时再引入外部队列 |

---

## 四、API 一览

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/auth/login` | 登录,返回 JWT(默认 12h) |
| GET | `/api/auth/me` | 当前用户 |
| GET | `/api/meta/agents` | Agent 注册表与流水线顺序 |
| GET | `/api/meta/models` | 可用模型候选 |
| POST | `/api/datasets` | multipart 上传(csv/xlsx/xls,≤50MB),明细行入库 |
| GET | `/api/datasets` | 我的数据集 |
| GET | `/api/datasets/<id>/preview` | 字段画像 + 前 50 行 |
| GET | `/api/datasets/<id>/rows` | 明细行分页读取(page/page_size) |
| POST | `/api/runs` | 发起运行(`kind/dataset_id/stages?/stage_name?/question?/model?`) |
| GET | `/api/runs` | 历史(分页 + kind/status 过滤) |
| GET | `/api/runs/<id>` | 详情(进度/环节/结果/产物) |
| POST | `/api/runs/<id>/cancel` | 取消 |
| GET | `/api/files/<kind>/<name>` | 受保护下载(`kind ∈ charts/reports/cleaned`,支持 `?token=` 供 `<img>` 使用) |

---

## 五、数据库

四张表(参考 DDL:`scripts/schema_mysql.sql`;日常建表用 `flask --app run init-db`):

- `users` —— 用户(scrypt 密码哈希,`is_admin` 管理员标记)
- `datasets` —— 数据集元数据(行数、列名、`data_version` 版本哈希)
- `dataset_rows` —— 明细行,每行一条 JSON(`payload_json`),`(dataset_id, row_index)` 复合索引
- `pipeline_runs` —— 运行记录与结果(状态机、`stages_json`、产物、取消标记)

设计要点:

- 上传时 pandas 解析后按 1000 行/批写入 `dataset_rows`,分析/预览一律从该表还原 DataFrame;
- 原始文件仍备份在 `output/uploads/`(审计用途),不作为分析数据源;
- 大文件(数十万行以上)入库会明显变慢,建议控制单次上传规模或后续引入批量导入优化;
- 后续如需演进式迁移:`flask --app run db init/migrate/upgrade`(Flask-Migrate 已内置)。

### 工具 / 命令行

```bat
flask --app run init-db        :: 建表(幂等)
flask --app run seed-admin     :: 按 .env 创建管理员(幂等)
flask --app run create-user 张三   :: 创建普通用户(交互输入密码)
```

---

## 六、测试

```bat
.venv\Scripts\activate
pytest
```

- `tests/test_api.py`:登录、上传(含明细行入库)、数据集隔离(跨用户 404)、运行创建/取消/校验、分页;
- `tests/test_tools.py`:工具层纯计算(KPI、分组、预测降级、元数据列),不调用 LLM;
- 测试使用内存 SQLite,不依赖 MySQL 与百炼 Key;测试模式下线程池不执行真实任务。

---

## 七、Docker 一键部署

```bat
copy .env.example .env
:: 编辑 .env,填入 ALIYUN_API_KEY
docker compose up -d --build
```

包含 `mysql`(8.4,utf8mb4)与 `web`(waitress,启动时自动 init-db + seed-admin)两个服务,
数据卷挂载 `./output` 与 `./data`。任务在 web 容器内线程池执行,无需额外 worker。

---

## 八、配置项(.env)

| 变量 | 默认 | 说明 |
|---|---|---|
| `DATABASE_URL` / `MYSQL_*` | — | 数据库连接(URL 优先) |
| `FLASK_SECRET_KEY` / `JWT_SECRET_KEY` | dev 值 | 生产必改 |
| `JWT_EXPIRES_HOURS` | 12 | 登录有效期 |
| `ALIYUN_API_KEY` / `ALIYUN_BASE_URL` | — / DashScope 兼容端点 | 百炼接入 |
| `DEFAULT_LLM_MODEL` | qwen-plus | 默认模型 |
| `AGENT_MAX_RETRIES` / `AGENT_TIMEOUT_SECONDS` / `AGENT_MAX_CONCURRENCY` | 2 / 180 / 2 | Agent 运行控制 |
| `AGENT_RETRY_BACKOFF_SECONDS` | 1.0 | 指数退避基数 |
| `RUN_MAX_CONCURRENCY` | 2 | Web 内任务线程池并发上限 |
| `MAX_UPLOAD_MB` | 50 | 上传上限 |

---

## 九、安全说明

- 密码:werkzeug scrypt 哈希;登录失败不区分"用户不存在/密码错误";
- JWT:无状态,12h 过期;文件下载路由额外允许 `?token=`(仅用于 `<img>` 等无法带头的场景);
- 数据隔离:所有数据集/运行查询强制 `owner_id` 过滤;
- 文件下载:登录 + 路径穿越防护 + 跨用户产物拦截(管理员除外);
- 上传:扩展名白名单 + 大小限制 + UUID 重命名落盘;
- 生产部署:务必修改 `FLASK_SECRET_KEY` / `JWT_SECRET_KEY` 与初始管理员密码,并置于 HTTPS 之后。

---

## 十、与原项目的对应关系

| 能力 | 原项目(auto-analyze) | 本项目(auto-analyze0) |
|---|---|---|
| Agent 流水线 / 7 Agent / 10 工具 | openai-agents + litellm 四家 | 原样迁移,固定阿里百炼(OpenAI 兼容,去掉 litellm) |
| Web 壳 | Django + DRF | Flask + JWT + Vue 3 SPA |
| 数据库 | SQLite(Django)+ Mongo/CSV | MySQL 8:元数据 + 明细行(dataset_rows) |
| 任务执行 | Celery + Redis + django-celery-beat | Web 进程内线程池(单进程,简单优先) |
| 认证 | Django Session + DRF Token | JWT |
| 文件下载 | `/media/` 直出 | 受保护路由(owner 校验 + 防穿越) |
| 定时任务 | celery-beat | 未包含(需要时加独立调度进程或系统计划任务) |
