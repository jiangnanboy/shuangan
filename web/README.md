﻿﻿﻿# ShuangAn Console · 双安控制台

基于 [ShuangAn (双安)](..) 框架构建的多租户 Web 控制台：开发者通过它获得
框架能力的可视化入口，非开发者可直接在浏览器里对话、审阅工单、查看设备并维护系统。

## Monorepo 布局

```
web/
├── backend/      FastAPI：多租户 IAM、Agent 网关(REST+SSE)、连接器配置、看板 API、审计
├── frontend/     React 18 + TypeScript + Vite + Ant Design 5：聊天控制台 + 运维看板
└── deploy/       docker-compose / nginx / 环境模板（生产形态）
```

## 路线（里程碑）

- [x] P0 骨架：后端可启动 + 前端可构建
- [x] P1 多租户 IAM：Organization / Member / Role、注册登录、JWT、租户作用域
- [x] P2 Agent 网关：会话、SSE 消息流、写操作 propose→confirm、历史持久化
- [x] P3 连接器配置管理：租户级连接器 CRUD/测试连接、凭据加密存储、Agent 组装映射
- [x] P4 运维看板：设备/工单/备件/预警列表与设备详情 + 服务端 TTL 缓存
- [x] P5 监控大盘：系统健康、租户用量、会话审计回放、成本估算
- [x] P6 生产加固：Docker 全栈、nginx/HTTPS、密钥管理、前端中英切换、部署文档
- [x] P7 租户模型设置：控制台按组织配置 LLM（本地 Ollama / 线上 OpenAI 兼容统一入口，API Key 加密存储、测试连接、覆盖全局默认模型）
- [x] P8 组织管理后台：成员/角色/邀请管理界面，连接器/模型/监控整合进「组织管理」，邀请链接支持接受（注册）与加入（已登录）
- [x] P9 普通注册体验：组织可开启「自助注册」（注册页直接加入为普通成员）、管理员一键重置成员密码、登录页忘记密码（SMTP 邮件 + 管理员兜底）
- [x] P10 可视化工作流编排：拖拽画布（React Flow）搭建步骤 + 连线依赖，配置失败策略/参数/触发器；后台调度器自动运行定时/条件/告警工作流，手动运行 + 运行历史

## 已实现的 API（v1）

认证与组织：`POST /auth/register|login|refresh`、`GET /auth/me`、
`/organizations/{org}`（成员/角色/邀请）。详见后端 `app/api/auth.py`、`orgs.py`。

Agent 网关（均需组织成员身份，`{organization_id}` 作用域）：

| 方法与路径 | 说明 |
|---|---|
| `GET/POST …/chat/sessions` | 会话列表 / 新建（member+） |
| `GET/DELETE …/chat/sessions/{id}` | 会话详情（含消息）/ 删除（admin+） |
| `GET …/chat/sessions/{id}/messages` | 历史（`?after=` 游标增量） |
| `POST …/chat/sessions/{id}/messages` | 发送消息并执行一个 Agent 回合 |
| `GET …/chat/sessions/{id}/events` | SSE 事件流（历史回放 + 实时推送） |
| `GET …/connectors/catalog` | 可接入的连接器类型目录 |
| `GET/POST …/connectors` | 连接器列表 / 新建（admin+，secret 加密存储） |
| `PATCH/DELETE …/connectors/{id}` | 更新（掩码保留原密钥）/ 删除（admin+） |
| `POST …/connectors/{id}/test` | 测试连接（admin+，框架真实 connect） |
| `GET …/llm/catalog` | 支持的模型提供商目录（ollama / deepseek / openai_compat） |
| `GET/PUT …/llm` | 读取（密钥脱敏）/ 保存组织的模型设置（PUT 为 admin+） |
| `POST …/llm/test` | 测试模型连通（admin+，与 Agent 同一 LLM 通道的真实 completion） |
| `GET …/workflows/nodes` | 拖拽画布的节点目录（触发器 + 步骤节点，源自框架能力自省） |
| `GET/POST …/workflows` | 工作流列表 / 新建（POST 为 admin+） |
| `GET/PUT/DELETE …/workflows/{id}` | 详情 / 更新 / 删除（写操作 admin+） |
| `POST …/workflows/{id}/run` | 手动运行一个工作流 |
| `GET …/workflows/{id}/runs` | 运行历史 |
| `GET …/ops/overview` | 看板概览：设备/工单/备件/预警统计 + 近期数据 |
| `GET …/ops/assets` `…/assets/{id}` | 设备列表（搜索/类型）/ 详情（含未关闭工单、兼容备件） |
| `GET …/ops/work-orders` | 工单列表（`status`/`priority`/`asset_id` 过滤） |
| `GET …/ops/spare-parts` | 备件列表（`below_reorder=true`） |
| `GET …/ops/alerts` | 预警流：开放高风险/预测工单 + 低库存备件 |
| `GET …/monitor/usage` | 组织用量（成员/角色/会话/消息/趋势/活跃用户，admin+） |
| `GET …/monitor/sessions` | 会话审计回放索引（发起人/消息量，admin+） |
| `GET …/monitor/cost` | 成本估算（模型/Token/费用，近似，admin+） |
| `GET /admin/system` `GET /admin/tenants` | 平台健康/租户用量（仅平台运维） |

角色约束：`viewer` 只读（可看会话/历史/事件流），`member+` 可创建会话与发送消息，
`admin+` 可删除会话。发送消息权限在服务端二次校验（`role_rank`）。

### 关于 SSE

`EventSource` 无法携带 `Authorization` 头，故事件流支持 `?access_token=` 查询参数
（生产环境必须走 HTTPS）。事件为 JSON：`message`（用户或助手消息）、
`turn_started`、`turn_done`、`heartbeat`；消息以整数 `id` 去重。

### 写操作 propose→confirm（两轮确认）

Agent 发起写操作（如创建工单）时不直接执行：回合结束的助手消息会带
`requires_confirmation=true`（写入请求被框架按 `chat_id+user_id` 挂起）。
只有发起该写入的成员发送确切肯定词（“是”“确认”“yes”…）才会真正执行；
其它内容（含“拒绝”或新的提问）都会取消该待确认写入。Web 端提供“批准执行/拒绝”
按钮，语义与上述一致（权限由服务端按用户作用域强制）。

### 连接器与凭据（P3）

- 每组织最多一个「资产连接器」（CMMS：generic_cmms / sap_pm / maximo / upkeep /
  excel_csv / sql），它会自动注入该组织对话 Agent（启动时连接并加载设备档案）。
  其它类型（IoT / 文档 / 通信 / 日历）可配置与测试，暂不注入 Agent。
- 密钥字段（`*token*`、`*secret*`、`*api_key*`、`*password*` 等）用 Fernet 加密落库，
  API 永远只返回脱敏掩码；`PATCH` 传回掩码即表示保留原密钥。
- 测试连接复用框架真实 `connect()`（REST 模式会校验端点）。连接器配置变更会令该组织的
  Agent 重建（`gateway.invalidate_agent`）。
- 生产环境必须设置稳定密钥：`SHUANG_CONSOLE_ENCRYPTION_KEY`（Fernet 32 字节 urlsafe
  base64）。未设置时开发环境会由 JWT secret 派生，仅供本地使用。

### 模型与提供商（P7）

对话 Agent 的 LLM 默认取自全局环境变量 `SHUANG_CONSOLE_DEFAULT_LLM`（如
`ollama:llama3:8b`、`deepseek:deepseek-chat`，云端需同时给出对应密钥环境变量）。
多租户部署中，每个组织还可以在控制台「模型」页**独立覆盖**该默认值：

- 提供商目录：`ollama`（本地 Ollama，无需 Key）与 `openai_compat`（线上统一入口，
  **Base URL + API Key + 模型名三项**）。DeepSeek / 通义千问 / 中转网关等线上第三方都走
  OpenAI 兼容协议，页面提供常用官方端点一键填充。
- API Key 使用与连接器相同的 Fernet 加密落库，接口只回脱敏掩码；把掩码原样
  提交即表示保留原密钥；切换到 Ollama 时会自动清空遗留密钥。
- 保存并启用即令该组织 Agent 重建（`gateway.invalidate_agent`），下次对话
  立即生效；组织配置优先级高于全局默认值。
- 「测试连接」与 Agent 使用**同一个** `LLMProvider` 通道发起真实 completion，
  绿色即代表对话真正可用；未安装 `litellm` 或参数缺失时会返回明确的中文原因。
- 成本估算页会自动反映当前组织生效的模型（组织配置 > 全局默认）。

### 组织管理后台（P8）

顶部导航按角色区分：所有成员可用「对话」「看板」；owner/admin 额外进入
「组织管理」，内含 **成员 / 连接器 / 模型 / 监控** 四个页签：

- **成员**：成员列表与角色调整（角色等级约束与后端一致，owner 管全部、admin 管
  member/viewer）、移出成员、**重置成员密码**（生成一次性链接），以及邀请成员——
  生成 `?invite=<token>` 一次性链接；对方打开未登录则注册即加入（accept），
  已登录账号打开则直接加入（join）。
- **开放注册（P9）**：组织可开启「允许自助注册」，开启后注册页出现该组织选项，
  新用户填姓名/邮箱/密码即直接成为普通成员（普通后台的注册体验）；关闭则退回邀请。
- **找回密码（P9）**：登录页「忘记密码」发重置邮件（需配置 SMTP）；未配 SMTP 时
  由管理员在成员页生成重置链接复制给对方，两种方式都走 `?reset=<token>` 设置新密码。
- **连接器 / 模型**：即 P3/P7 的管理界面，收拢进后台而非与日常页签平级。
- **监控**：组织用量/审计/成本估算；平台运维账号在页内可见平台级监控。
- 普通成员（member/viewer）不再看到配置类页签，界面与权限一致。

### 运维看板（P4）

- 看板**直连**组织资产连接器（不依赖 LLM），同样走「测试连接」的框架 `connect()`；
  每次读取结果在服务端缓存 30 秒（`SHUANG_CONSOLE_OPS_CACHE_SECONDS`），连接器
  配置变更即失效。
- 「预警」= CMMS 可感知的风险：未关闭的高风险/预测性工单 + 低于再订购点的备件
  （框架没有连接器级的报警读取能力，IoT 传感器告警接入留待后续里程碑）。

### 监控大盘（P5）

- 组织级（usage / audit / cost）需要 `admin+` 角色；平台级 `/admin/*` 仅限
  `SHUANG_CONSOLE_PLATFORM_ADMIN_EMAILS`（逗号分隔邮箱）中的人员。
- 会话审计「回放索引」基于已持久化的聊天消息（发起人、消息量、最近活动）；
  逐条回放可直接复用聊天历史接口。
- 成本为**近似值**：控制台记录全文而非 token 计量，按字符估算 token（混合
  中英文 0.6 字/token），仅对已知价目表的模型计费，本地/未知模型按免费计，
  所有数字均在页面标注「估算」。

## 本地开发（无需 Docker / PostgreSQL）

后端（SQLite + uvicorn）：

```bash
python -m venv backend/.venv
backend\.venv\Scripts\python -m pip install -e ..\..           # 安装 shuangan-ai（核心）
backend\.venv\Scripts\python -m pip install -e backend
backend\.venv\Scripts\python -m uvicorn app.main:app --app-dir backend --port 8000
```

让 Agent 具备智能问答能力（任选其一）：

- **图形化**：注册/登录后进入顶部「组织管理 → 模型」（仅 owner/admin），选择提供商
  （本地 Ollama，或线上 OpenAI 兼容接口——点 DeepSeek 官方等快捷端点自动填入 Base URL），
  填写模型名与密钥后点击「测试连接」，保存并启用即可。
- 或直接用全局环境变量（作为所有组织的默认值，可被「模型」页覆盖）：

```bash
set SHUANG_CONSOLE_DEFAULT_LLM=ollama:llama3:8b        # 本地免费
set SHUANG_CONSOLE_DEFAULT_LLM=deepseek:deepseek-chat  # DeepSeek（需 DEEPSEEK_API_KEY）
set SHUANG_CONSOLE_DEFAULT_LLM=qwen:qwen-plus          # 通义千问（需 DASHSCOPE_API_KEY）
```

未配置 LLM 时，聊天会给出明确提示（不伪造模型回复）。

健康检查：`http://localhost:8000/healthz`；API 文档：`http://localhost:8000/docs`

前端（Vite dev，默认代理 /api 到 8000）：

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173
```

浏览器打开后：注册一个组织（自动成为 owner）→ 左侧新建会话 → 开始对话。

## 生产形态（需 Docker）

见 `deploy/docker-compose.yml`（backend + frontend(nginx) + PostgreSQL），
数据库使用 PostgreSQL；后端通过 `SHUANG_CONSOLE_DB_URL` 指向它。



### 生产部署（P6）

完整中英指导见 `deploy/README.md`。快速上手：

```bash
cd web/deploy
cp .env.example .env
python scripts/gen-secrets.py >> .env   # 生成强密钥（JWT / Fernet / PG）
docker compose up -d --build
```

- 栈：postgres + backend + frontend(nginx 托管 SPA 并反代 /api 与 SSE)。
- HTTPS：nginx 内置可选 TLS 示例（挂载 `./certs`），也支持在自有负载均衡终结。
- 后端固定单 worker（进程内 Agent 网关状态）。
- 前端右上角提供 中/EN 切换（UI 文案级；服务端数据型提示仍为中文，后端 i18n 为后续迭代）。
