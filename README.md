<div align="center">
  <picture>
    <img alt="ShuangAn Logo" src="docs/assets/shuangan-logo.svg" height="220">
  </picture>
  <h1>ShuangAn (双安)</h1>
  <p><strong>面向中国工业环境的预测性维护 AI 框架</strong></p>
  <p>
    <a href="#-安装">安装</a> ·
    <a href="#-快速开始">快速开始</a> ·
    <a href="#-架构概览">架构</a> ·
    <a href="#-领域模型">领域模型</a> ·
    <a href="#-连接器生态">连接器</a> ·
    <a href="#-自主监控">自主监控</a> ·
    <a href="#-mcp-server">MCP</a> ·
    <a href="#-部署">部署</a>
  </p>
  <br>
  <p>
    <a href="README_EN.md">English</a>
  </p>
  <br>
</div>

---

## 📋 目录

1. [项目简介](#-项目简介)
2. [功能亮点](#-功能亮点)
3. [架构概览](#-架构概览)
4. [安装](#-安装)
5. [快速开始](#-快速开始)
6. [配置指南](#-配置指南)
7. [领域模型](#-领域模型)
8. [连接器生态](#-连接器生态)
9. [自主监控](#-自主监控)
10. [MCP Server](#-mcp-server)
11. [部署](#-部署)
12. [开发指南](#-开发指南)
13. [v0.3.0 修复记录](#-v030-修复记录)
14. [许可证](#-许可证)

---

## 🎯 项目简介

**ShuangAn (双安)** 是一个开源 Python 框架，用于构建专注于工业预测性维护的 AI Agent，针对中国工业环境进行了深度优化。基于大语言模型（LLM）和五层分层架构设计，专注于解决工业设备维护中的三大核心痛点：

1. **经验传承难** —— 将资深工程师的经验转化为可检索的知识库
2. **停机时间长** —— 提前预测设备故障，自动生成维护工单
3. **多系统对接难** —— 统一接入 CMMS、IoT、知识库、通信平台等多个系统

### 核心优势

| 特点 | 说明 |
|-----|------|
| **五层架构** | 清晰的职责划分，每一层可独立替换和扩展 |
| **国内优化** | 完整支持国内 LLM（通义千问、文心、智谱、混元、DeepSeek）、通信平台（微信、钉钉、飞书）、国家标准（GB/T） |
| **灵活可扩展** | 支持自定义连接器、工作流、提示词，能力声明自动发现 |
| **生产级质量** | 完整的测试覆盖、可观测性、安全沙盒模式、MCP 协议支持 |

### Web 控制台（ShuangAn Console）

`web/` 目录内置一整套多租户 Web 控制台（FastAPI 后端 + React 前端），既是开发者的框架能力可视化入口，也是非开发者可直接使用的运维工具：

| 能力 | 说明 |
|---|---|
| 多租户 IAM | Organization / Member / Role（owner/admin/member/viewer）、注册登录、JWT、邀请 |
| Agent 网关 | 会话管理、SSE 消息流、写操作 propose-confirm 两轮确认、历史持久化 |
| 连接器管理 | 租户级 CRUD / 测试连接、凭据加密存储、CMMS 自动注入对话 Agent |
| 模型管理 | 租户级模型设置页：本地 Ollama 或线上 OpenAI 兼容接口（Base URL + API Key + 模型名，支持 DeepSeek/通义千问等，含官方端点快捷填充），密钥加密存储、一键测试连通、覆盖全局默认模型 |
| 运维看板 | 设备 / 工单 / 备件 / 预警列表与详情（直连 CMMS，不依赖 LLM） |
| 监控大盘 | 系统健康、租户用量、会话审计回放、成本估算（平台白名单） |
| 生产部署 | Docker Compose 全栈、nginx/HTTPS、密钥管理、前端中/EN 切换 |

接口与里程碑见 `web/README.md`；部署指南见 `web/deploy/README.md`。里程碑 P0-P8 全部完成（含租户模型设置、组织管理后台、自助注册与密码找回），控制台后端测试 64 项通过。

### 🖼️ 控制台界面导览（截图）

以一个“管理员创建组织、普通成员自助加入”的典型流程为例，说明日常使用方法（截图来自本地演示数据，账号名仅供参考）：

**① 注册 / 登录入口** —— 首次使用先注册，已有账号直接登录；忘记密码可在登录页申请重置链接。

![01 登录页](docs/screens/01-login.png)

**② 注册并创建组织（管理员）** —— 填写组织名称、姓名、邮箱与密码，点击“创建组织并开始”。注册者自动成为该组织的所有者（管理员）。

![02 注册并创建组织](docs/screens/02-register-org.png)

**③ 管理员控制台** —— 所有者/管理员登录后拥有完整导航：**对话 / 看板 / 组织管理**，负责会话问答、运维看板与后台配置。

![03 管理员控制台](docs/screens/03-console-admin.png)

**④ 组织管理 · 成员与角色** —— 在“组织管理 → 成员”页可查看成员、调整角色、重置密码、生成邀请链接；勾选“允许自助注册”后，新用户无需邀请即可注册加入为普通成员——这也是普通同事进入系统的入口。

![04 组织管理-成员页](docs/screens/04-org-members.png)

**⑤ 普通成员自助注册加入** —— 开放注册开启后，注册页会出现“加入的组织”下拉并默认选中本组织，填好资料点击“注册并加入”即可。

![05 注册并加入组织](docs/screens/05-register-join.png)

**⑥ 普通成员控制台** —— 普通成员登录后只有 **对话 / 看板** 两个导航，看不到“组织管理”。日常使用就是在这里提问、查看运维数据；后台管理由管理员完成，普通成员无需操作管理功能。

![06 普通成员控制台](docs/screens/06-console-member.png)

**⑦ 忘记密码** —— 提交账号邮箱申请重置链接（2 小时内有效）；若部署未配置 SMTP，管理员可在“成员”页为成员直接生成重置链接。

![07 忘记密码](docs/screens/07-forgot-password.png)

---

## ✨ 功能亮点

### 🔧 预测性维护

| 功能 | 说明 |
|-----|------|
| **传感器数据接入** | 支持 MQTT、OPC UA 工业协议，实时接入振动、温度、压力等传感器数据 |
| **趋势预测分析** | 基于线性回归的传感器趋势预测，计算阈值穿越时间和置信度 |
| **异常检测** | 基于 Z-score 的统计异常检测，自动识别偏离正常范围的传感器读数 |
| **自主决策引擎** | 根据预测和异常自动决策：报警 → 通知 → 工单 → 升级 |
| **预测性工单生成** | 自动生成预测性维护工单，在故障发生前进行预防性维护 |
| **自动化工作流** | 完整的端到端流水线：传感器报警 → 诊断 → 工单 → 通知 → 调度 |

### 🏭 工业维护专家

| 功能 | 说明 |
|-----|------|
| **设备档案管理** | ISO 14224 + GB/T 标准对齐，8 种设备类型，A/B/C 关键度分级 |
| **故障模式识别** | 自动识别设备典型故障模式，匹配 ISO 14224 和 GB 故障码 |
| **智能工单管理** | 4 种工单类型（纠正、预防、预测、改进），完整生命周期管理 |
| **备件库存追踪** | 备件库存管理、再订购点追踪、兼容性匹配 |

### 🤖 AI 智能问答

| 功能 | 说明 |
|-----|------|
| **自然语言对话** | 用中文与系统对话，提问设备维护问题 |
| **RAG 增强检索** | 基于设备手册、历史工单、维护规程等资料检索答案 |
| **多 LLM 支持** | 通过 LiteLLM 支持 100+ LLM 提供商，包括国内主流模型 |
| **中文实体解析** | 基于字典的中文工业术语分词，精准匹配设备实体 |

---

## 🏗️ 架构概览

ShuangAn 采用**五层分层架构**，每一层职责单一，通过稳定的契约与相邻层通信，可独立替换或扩展而不影响其他层。

```
┌─────────────────────────────────────────────────────────────────────────────┐
│  第 1 层：通道层 (Channel Layer)                                             │
│  ┌─────────────────────────────────────────────────────────────────────┐    │
│  │  微信 • 钉钉 • 飞书 • Slack • Telegram • 邮件 • MCP Server          │    │
│  └─────────────────────────────────────────────────────────────────────┘    │
└─────────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  第 2 层：Agent 运行时层 (Agent Runtime)                                     │
│  ┌─────────────────────────────────────────────────────────────────────┐    │
│  │  • Entity Resolver (实体解析) — 中文工业术语分词                       │    │
│  │  • Context Gathering (上下文收集) — 异步并行                           │    │
│  │  • LLM Loop (LLM 循环) — 工具调用                                    │    │
│  │  • Workflow Engine (工作流引擎)                                      │    │
│  └─────────────────────────────────────────────────────────────────────┘    │
└─────────────────────────────────────────────────────────────────────────────┘
                                      │
          ┌───────────────────────────┼───────────────────────────┐
          ▼                           ▼                           ▼
┌──────────────────────┐  ┌───────────────────────┐  ┌─────────────────────────┐
│  第 3 层：领域模型   │  │  第 4 层：LLM 抽象    │  │  第 5 层：连接器生态    │
│  (Domain Model)      │  │  (LLM Abstraction)    │  │  (Connector Ecosystem)  │
│  ┌────────────────┐  │  │  ┌─────────────────┐  │  │  ┌───────────────────┐  │
│  │ Asset          │  │  │  │  LiteLLM 集成    │  │  │  │ CMMS             │  │
│  │ WorkOrder      │  │  │  │  100+ LLM 提供商 │  │  │  │ IoT / 传感器     │  │
│  │ Alarm          │  │  │  │  国内 LLM 优先   │  │  │  │ 文档 / 知识库    │  │
│  │ FailureMode    │  │  │  └─────────────────┘  │  │  │ 通信平台          │  │
│  │ MaintenancePlan│  │  │                       │  │  │ 日历/排班         │  │
│  │ SparePart      │  │  │                       │  │  └───────────────────┘  │
│  └────────────────┘  │  │                       │  │                         │
└──────────────────────┘  └───────────────────────┘  └─────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  可观测性 (Observability) — 日志 + 追踪 + 成本                               │
│  • structlog 结构化日志    • ActionTracer 行动追踪    • Cost Tracking 成本追踪│
└─────────────────────────────────────────────────────────────────────────────┘
```

### 数据流示例

```
用户消息: "P-201 泵的振动偏高"
    │
    ▼
通道层 (钉钉 / CLI / 微信)
    │  IncomingMessage { text, chat_id }
    ▼
Agent.handle_message()
    │
    ├─► EntityResolver.resolve("P-201 泵的振动偏高")
    │   └── matches Asset(id="P-201")  [中文分词 → 精确匹配, confidence=1.0]
    │
    ├─► _gather_context() —— 并行连接器调用
    │   ├── CMMS.read_work_orders(asset_id="P-201")  → 3个工单
    │   ├── CMMS.read_spare_parts(asset_id="P-201")   → 2个备件
    │   └── DocumentStore.search("振动偏高", asset_id="P-201")  → 2段手册
    │
    ├─► _build_messages() —— 注入上下文到系统提示词
    │
    ├─► _llm_loop() —— LLM 调用，启用内置工具
    │   ├── LLM 可能调用工具 (search_assets, read_work_orders, …)
    │   └── 最终文本响应
    │
    ▼
响应 → 通道 → 用户
```

---

## 📦 安装

### 最小安装

```bash
pip install shuangan-ai
```

### 按需安装

```bash
# LLM 支持（推荐）
pip install shuangan-ai[litellm]

# MQTT 传感器
pip install shuangan-ai[mqtt]

# OPC UA 传感器
pip install shuangan-ai[opcua]

# 国内通信平台（微信、钉钉、飞书）
pip install shuangan-ai[chinese-chat]

# 多个功能组合
pip install shuangan-ai[litellm,mqtt,opcua,chinese-chat]
```

### 完整安装

```bash
pip install shuangan-ai[all]
```

> **Python 版本要求**: >=3.11

---

## 🚀 快速开始

### 方式 1：使用 YAML 配置（推荐）

创建 `config.yaml`：

```yaml
plant:
  name: "上海化工一厂"
  id: "PLANT-001"

llm:
  provider: "openai"
  model: "qwen-plus"
  api_key: "${QWEN_API_KEY}"
  base_url: "https://dashscope.aliyuncs.com/compatible-mode/v1"

channels:
  - type: dingtalk
    webhook: "${DINGTALK_WEBHOOK}"
    secret: "${DINGTALK_SECRET}"

connectors:
  - type: generic_cmms
    base_url: "${CMMS_URL}"
    auth:
      type: bearer
      token: "${CMMS_TOKEN}"
    schema_file: "cmms_mapping.yaml"

sandbox: true  # 只读模式（不会创建工单）
```

启动 Agent：

```python
from shuangan import Agent

agent = Agent.from_config("config.yaml")
await agent.start()
```

### 方式 2：编程式创建

```python
from shuangan import Agent, Plant, Asset, AssetType
from shuangan.connectors.comms.dingtalk import DingTalkConnector

plant = Plant(name="上海化工一厂")
dingtalk = DingTalkConnector(
    webhook="https://oapi.dingtalk.com/robot/send?access_token=xxx",
    secret="SECxxx"
)

agent = Agent(plant=plant)
await agent.add_channel(dingtalk)
await agent.start()
```

### 方式 3：CLI 快速体验

```bash
cd examples/quickstart

# 使用本地 Ollama（免费，无需 API Key）
python agent_cn.py --llm ollama:llama3

# 或使用通义千问（国内推荐）
export DASHSCOPE_API_KEY="你的 API 密钥"
python agent_cn.py --llm qwen:qwen-plus
```

---

## 🔧 配置指南

### LLM 配置

ShuangAn 通过 LiteLLM 支持 100+ LLM 提供商，国内模型开箱即用：

| 提供商 | 配置字符串 | 环境变量 |
|-----|---------|--------|
| **通义千问** | `qwen:qwen-plus` | `DASHSCOPE_API_KEY` |
| **文心一言** | `wenxin:ernie-4.0` | `QIANFAN_API_KEY` + `QIANFAN_SECRET_KEY` |
| **智谱 AI** | `zhipu:glm-4` | `ZHIPUAI_API_KEY` |
| **腾讯混元** | `hunyuan:hunyuan-pro` | `TENCENTCLOUD_SECRET_ID` + `TENCENTCLOUD_SECRET_KEY` |
| **DeepSeek** | `deepseek:deepseek-chat` | `DEEPSEEK_API_KEY` |
| **Ollama** | `ollama:llama3:8b` | 无需 API Key |

切换提供商只需一行：

```python
# 从 OpenAI 切换到通义千问
agent = Agent(llm="qwen:qwen-plus")

# 切换到 Ollama（本地免费）
agent = Agent(llm="ollama:llama3:8b")
```

### 通信平台配置

#### 企业微信

```python
from shuangan.connectors.comms.wechat import WeChatConnector

connector = WeChatConnector(
    corpid="企业 ID",
    corpsecret="应用密钥",
    agentid="应用 Agent ID",
)
```

#### 钉钉

```python
from shuangan.connectors.comms.dingtalk import DingTalkConnector

connector = DingTalkConnector(
    webhook="https://oapi.dingtalk.com/robot/send?access_token=xxx",
    secret="SECxxx",
)
```

#### 飞书

```python
from shuangan.connectors.comms.feishu import FeishuConnector

connector = FeishuConnector(
    app_id="应用 ID",
    app_secret="应用 Secret",
)
```

### 沙盒模式

在开发和测试阶段，启用沙盒模式可以防止意外的写操作：

```yaml
sandbox: true  # 只读模式：写操作（创建工单、发送消息等）仅记录日志，不实际执行
```

```python
agent = Agent(plant=plant, sandbox=True)
```

### 环境变量

所有敏感配置支持环境变量替换，在 YAML 中使用 `${VAR_NAME}` 语法：

```yaml
llm:
  api_key: "${QWEN_API_KEY}"

channels:
  - type: dingtalk
    webhook: "${DINGTALK_WEBHOOK}"
    secret: "${DINGTALK_SECRET}"
```

---

## 📊 领域模型

所有领域模型完全符合 **ISO 14224**（国际可靠性和维护数据标准）并与中国 **GB/T** 国家标准对齐。

### Asset（设备）

```python
from shuangan.domain import Asset, AssetType, Criticality
from datetime import date

asset = Asset(
    id="P-201",
    name="冷却水泵",
    type=AssetType.ROTATING_EQUIPMENT,
    location="生产车间 A",
    manufacturer="Grundfos",
    model="CR 32-2",
    serial_number="SN-123456",
    install_date=date(2022, 3, 15),
    criticality=Criticality.A,           # A/B/C 关键度分级
    equipment_class_code="PU",            # ISO 14224 设备码
    gb_equipment_code="21101",            # GB/T 35249 设备码
    gb_standard_ref=["GB/T 35249", "GB/T 40639"],  # 相关国家标准
)
```

**支持的设备类型**（8 种）：

| AssetType | 说明 |
|-----------|------|
| `ROTATING_EQUIPMENT` | 旋转设备（泵、压缩机、风机等） |
| `STATIC_EQUIPMENT` | 静设备（容器、换热器、管道等） |
| `ELECTRICAL` | 电气设备（电机、开关柜等） |
| `INSTRUMENTATION` | 仪表设备（传感器、变送器等） |
| `PIPING` | 管道系统 |
| `CIVIL_STRUCTURE` | 土建设施 |
| `SAFETY_SYSTEM` | 安全系统 |
| `AUXILIARY` | 辅助系统 |

### WorkOrder（工单）

```python
from shuangan.domain import WorkOrder, WorkOrderType, WorkOrderStatus, Priority

wo = WorkOrder(
    id="WO-2024-001-abc12345",   # UUID4 后缀防碰撞
    type=WorkOrderType.PREDICTIVE,  # 纠正/预防/预测/改进
    priority=Priority.HIGH,
    asset_id="P-201",
    description="基于振动分析的预测性维护",
)
```

**工单生命周期**：

```
CREATED → ASSIGNED → IN_PROGRESS → COMPLETED → CLOSED
                                                     ↘ CANCELLED
```

### Alarm（报警）

```python
from shuangan.domain import Alarm, Severity

alarm = Alarm(
    id="ALM-2024-001",
    asset_id="P-201",
    severity=Severity.WARNING,
    parameter="vibration_velocity_mm_s",
    value=6.8,
    threshold=7.1,
    unit="mm/s",
)
```

### FailureMode（故障模式）

```python
from shuangan.domain import FailureMode

fm = FailureMode(
    id="FM-BEAR-WEAR-01",
    name="轴承磨损",
    iso_code="BPFD",        # ISO 14224 故障码
    gb_code="0401",         # GB/T 40641 故障码
    description="轴承内圈或外圈磨损导致的性能退化",
)
```

### MaintenancePlan（维护计划）

```python
from shuangan.domain import MaintenancePlan

plan = MaintenancePlan(
    id="MP-2024-001",
    asset_id="P-201",
    name="季度润滑保养",
    interval_days=90,
    interval_hours=2160,
)
```

**支持的时间间隔单位**：`days`、`weeks`、`months`、`hours`

### SparePart（备件）

```python
from shuangan.domain import SparePart

part = SparePart(
    id="SP-SKF-6312",
    name="深沟球轴承 6312-2RS1",
    sku="SKF-6312-2RS1",
    quantity_on_hand=3,
    reorder_point=2,
    compatible_assets=["P-201", "P-202"],
)
```

---

## 🔌 连接器生态

### CMMS 连接器

| 连接器 | 说明 | 能力 |
|-------|------|------|
| `GenericCmmsConnector` | 通用 REST CMMS（零 Python 映射，YAML 配置） | 设备、工单、备件、故障模式 |
| `SapPmConnector` | SAP PM OData（S/4HANA） | 设备、工单、备件（BOM） |
| `MaximoConnector` | IBM Maximo OSLC/JSON | 设备、工单、备件、故障码 |
| `UpKeepConnector` | UpKeep REST v2 | 设备、工单、备件 |
| `ExcelCsvConnector` | Excel/CSV 文件（YAML Schema 映射 + 文件监控） | 设备、工单、备件 |
| `GenericSqlConnector` | SQL 数据库（PostgreSQL, SQL Server, SQLite, DB2） | 设备、工单 |

### IoT 连接器

| 连接器 | 说明 | 能力 |
|-------|------|------|
| `MqttConnector` | MQTT 发布/订阅（JSON, Sparkplug B, 原始载荷） | 传感器数据、报警 |
| `OpcUaConnector` | OPC UA 客户端（订阅式监控，安全策略支持） | 传感器数据、报警 |
| `SimulatedSensorConnector` | 模拟传感器（开发测试用） | 传感器数据 |

### 文档 / 知识库连接器

| 连接器 | 说明 | 推荐场景 |
|-------|------|---------|
| `DocumentStoreConnector` | 标准文档 RAG（ChromaDB + LangChain） | 简单应用，快速上手 |
| `RAGForgeConnector` | RAGForge 本地版（智能分块、重排序，零依赖） | 中等规模 |
| `QdrantRAGForgeConnector` | Qdrant 向量搜索 + RAGForge（混合搜索，持久化） | **生产环境推荐** |

### 通信平台连接器

| 连接器 | 说明 |
|-------|------|
| `WeChatConnector` | 企业微信 |
| `DingTalkConnector` | 钉钉（Webhook 模式） |
| `FeishuConnector` | 飞书 |
| `SlackConnector` | Slack（Socket Mode） |
| `TelegramConnector` | Telegram Bot |
| `EmailConnector` | 邮件（SMTP/IMAP + Gmail API） |

### 日历连接器

| 连接器 | 说明 |
|-------|------|
| `GoogleCalendarConnector` | Google Calendar（OAuth2 + 服务账号） |
| `OutlookCalendarConnector` | Microsoft 365 / Outlook（MSAL） |
| `ICalConnector` | iCal `.ics` 文件和 URL |
| `DingTalkCalendarConnector` | 钉钉日历 |
| `FeishuCalendarConnector` | 飞书日历 |

### 连接器能力声明

连接器通过 `Capability` 枚举声明可用功能，Agent 运行时据此自动发现并启用对应的 LLM 工具：

```python
from shuangan.connectors.capabilities import Capability

class MyConnector(BaseConnector):
    capabilities = frozenset({
        Capability.READ_ASSETS,
        Capability.READ_WORK_ORDERS,
        Capability.CREATE_WORK_ORDER,
    })
```

---

## 🤖 自主监控

ShuangAn 提供完整的自主监控模块（`shuangan.autonomous`），实现无需人工干预的持续预测性维护。

### 核心组件

| 组件 | 说明 |
|-----|------|
| `AutonomousMonitor` | 自主监控器 — 持续轮询传感器、运行预测、执行决策 |
| `TrendPredictor` | 趋势预测器 — 线性回归趋势分析、阈值穿越预测、异常检测 |
| `DecisionEngine` | 决策引擎 — 根据预测结果自动决策（报警/工单/通知/升级） |

### 使用示例

```python
from shuangan.autonomous import AutonomousMonitor

monitor = AutonomousMonitor(
    sensor_connector=sensors,
    cmms_connector=cmms,
    comms_connector=dingtalk,
    check_interval_seconds=300,     # 5 分钟检查一次
    asset_ids=["P-201", "COMP-301"],  # 监控的设备列表
    parameters=["vibration_velocity_mm_s", "temperature_c"],  # 监控的参数
    thresholds={
        "P-201": {"vibration_velocity_mm_s": 7.1},
    },
)

# 启动自主监控
await monitor.start()

# ... 持续运行 ...

# 停止监控
await monitor.stop()
```

### 决策规则

| 严重程度 | 预计阈值穿越时间 | 自动动作 |
|---------|---------------|---------|
| **CRITICAL** | ≤ 24 小时 | 立即创建工单 + 发送紧急通知 |
| **WARNING** | ≤ 72 小时 | 创建工单 + 发送报警 |
| **DEGRADING** | ≤ 168 小时（7 天） | 发送通知 + 建议排入维护计划 |
| **MONITOR** | 趋势恶化但未紧迫 | 加强监控频率 |
| **NORMAL** | 无风险 | 仅记录日志 |

### 趋势预测

```python
from shuangan.autonomous import TrendPredictor

predictor = TrendPredictor()

prediction = predictor.predict_trend(
    asset_id="P-201",
    parameter="vibration_velocity_mm_s",
    readings=[
        {"timestamp": "2026-04-10T02:30:00Z", "value": 4.1},
        {"timestamp": "2026-04-10T02:45:00Z", "value": 5.3},
        {"timestamp": "2026-04-10T03:00:00Z", "value": 6.8},
    ],
    threshold=7.1,  # 上限阈值
)

print(f"趋势方向: {prediction.trend_direction}")          # increasing
print(f"当前值: {prediction.current_value:.1f}")          # 6.8
print(f"24h 预测: {prediction.predicted_value_24h:.1f}")  # 从当前值外推
print(f"预计穿越阈值: {prediction.threshold_crossing_time}")
print(f"置信度: {prediction.confidence}")                  # high/medium/low
print(f"建议: {prediction.recommendation}")
```

---

## 🔌 MCP Server

通过 [Model Context Protocol](https://modelcontextprotocol.io/) 将 ShuangAn 的连接器能力暴露给 Claude Desktop、Cursor 等 AI 工具。

### 安装与启动

```bash
pip install shuangan-ai[mcp]
python -m shuangan.mcp --config config.yaml --port 8000
```

### 传输模式

| 模式 | 说明 | 推荐场景 |
|-----|------|---------|
| `stdio` | 标准输入/输出 | IDE 集成（Claude Desktop、Cursor） |
| `streamable-http` | HTTP SSE | 多客户端部署 |

### 功能

- **工具自动注册** — 根据连接器能力自动生成 MCP 工具
- **资源暴露** — 设备详情、工单、故障分类、能力自描述（`shuangan://v1/capabilities`）等
- **预置提示词** — 诊断、预防性计划、历史摘要
- **认证支持** — 静态 Bearer Token 认证，可扩展 `TokenVerifier` 接入 Vault/AKV

---

## 🚢 部署

### Docker

```bash
# 使用 docker-compose 一键启动（包含 ChromaDB + Mock CMMS）
cd deploy/docker
docker-compose up
```

`docker-compose.yml` 包含：
- **shuangan** — Agent 服务
- **ChromaDB** — 向量数据库
- **mock-cmms** — 模拟 CMMS 服务

### systemd

适用于裸机/VM 生产环境部署：

```bash
# 查看配置
ls deploy/systemd/
# shuangan.service  — systemd 服务单元
# shuangan.env.example — 环境变量模板

# 复制并编辑环境变量
cp deploy/systemd/shuangan.env.example /etc/shuangan/shuangan.env

# 启用服务
sudo systemctl enable shuangan
sudo systemctl start shuangan
```

systemd 服务单元包含安全加固：`ProtectSystem=strict`、`NoNewPrivileges`、专用用户/组。

### 环境变量

| 变量 | 说明 | 必需 |
|-----|------|------|
| `QWEN_API_KEY` | 通义千问 API 密钥 | 使用通义千问时 |
| `DASHSCOPE_API_KEY` | DashScope API 密钥 | 同上 |
| `DINGTALK_WEBHOOK` | 钉钉 Webhook URL | 使用钉钉时 |
| `DINGTALK_SECRET` | 钉钉签名密钥 | 使用钉钉时 |
| `CMMS_URL` | CMMS 服务地址 | 使用 REST CMMS 时 |
| `CMMS_TOKEN` | CMMS 认证令牌 | 同上 |

完整环境变量列表参见 `deploy/systemd/shuangan.env.example`。

---

## 🛠️ 开发指南

### 本地开发环境

```bash
# 克隆项目
git clone https://github.com/jiangnanboy/shuangan.git
cd shuangan

# 安装开发依赖
pip install -e ".[dev,test,docs,litellm,all]"

# 运行测试
pytest tests/

# 代码格式化
ruff format
ruff check

# 类型检查
mypy src/shuangan
```

### 创建自定义连接器

```python
from shuangan.connectors.base import BaseConnector, ConnectorHealth
from shuangan.connectors.capabilities import Capability
from shuangan.domain import Asset

class MyCmmsConnector(BaseConnector):
    capabilities = frozenset({
        Capability.READ_ASSETS,
        Capability.READ_WORK_ORDERS,
    })

    async def read_assets(self) -> list[Asset]:
        # 实现您的 CMMS 读取逻辑
        return []

    async def health_check(self) -> ConnectorHealth:
        return ConnectorHealth(ok=True, message="健康")
```

详细指南参见 [自定义连接器开发指南](docs/connectors/custom.md)。

### 项目结构

```
src/shuangan/
├── agent/                  # Agent 运行时
│   ├── runtime.py          # 核心 Agent 循环
│   ├── entity_resolver.py  # 实体解析（含中文分词）
│   └── prompts.py          # 提示词模板
├── autonomous/             # 自主监控模块
│   ├── monitor.py          # 自主监控器
│   ├── predictor.py        # 趋势预测器
│   └── decision_engine.py  # 决策引擎
├── domain/                 # 领域模型
│   ├── asset.py            # 设备
│   ├── work_order.py       # 工单
│   ├── alarm.py            # 报警
│   ├── failure_mode.py     # 故障模式
│   ├── maintenance_plan.py # 维护计划
│   ├── spare_part.py       # 备件
│   ├── plant.py            # 工厂
│   ├── calendar.py         # 日历事件
│   └── services/           # 领域服务
├── llm/                    # LLM 抽象层
│   ├── provider.py         # LiteLLM 桥接
│   └── tools.py            # 工具定义
├── connectors/             # 连接器生态
│   ├── cmms/               # CMMS 连接器
│   ├── iot/                # IoT 连接器
│   ├── docs/               # 文档/知识库连接器
│   ├── comms/              # 通信平台连接器
│   ├── calendar/           # 日历连接器
│   └── sql/                # SQL 连接器
├── config/                 # 配置系统
│   ├── schema.py           # 配置 Schema
│   └── loader.py           # YAML + 环境变量加载
├── workflows/              # 工作流引擎
│   ├── engine.py           # 工作流引擎
│   └── builtins/           # 内置工作流
├── mcp/                    # MCP Server
│   ├── server.py           # FastMCP 服务
│   ├── tools.py            # 工具注册
│   ├── resources.py        # 资源暴露
│   ├── prompts.py          # 提示词
│   └── auth.py             # 认证
├── observability/          # 可观测性
│   ├── logging.py          # structlog 配置
│   ├── tracing.py          # ActionTracer
│   └── cost.py             # 成本追踪
├── introspect/             # 框架自描述（describe / capabilities）
├── cli.py                  # shuang 命令行入口（shuang describe）
└── exceptions.py           # 异常层次
```

---

## 🆕 v0.3.1 更新

本次更新新功能到 ShuangAn（双安），主要包含：

| 模块 | 新功能 |
|-----|-------|
| 设备/实体解析 | `Asset.aliases` 别名字段；整词 ID 匹配；解析裁决（高/中/低置信度带）；可回答的消歧（支持中文序数「第二个」/「第2个」） |
| Agent 运行时 | 人机回环写确认（默认开启）；写目标授权门；基于索引的 `[n]` RAG 引用；输出权威门（空响应/回声/工具调用泄漏检测） |
| 故障模式 | `READ_FAILURE_MODES` 声明式能力；Excel/SQL/GenericCMMS 三处故障模式源；`Asset.failure_modes` 关联 |
| 文档 RAG | 章节感知分块、父文档检索、可切换 embedder、Docling 布局解析、BM25+RRF 混合检索、交叉编码器重排 |
| 工单 ID | 确定性内容哈希 `WO-AUTO-<sha8>`（重复创建同一逻辑工单收敛为同一 ID） |
| 工作流 | `WorkflowContext.resolve_input_value`（传递原始对象）；写步骤超时/异常不重试 |
| 配置 | `confirmations` 配置键（默认 `true`）；`docs-rag-pro` 等新 extras |

详细变更请参见 [CHANGELOG.md](CHANGELOG.md)。

---

## 🩹 v0.3.0 修复记录

### 趋势预测公式修正

**问题**：趋势预测从回归原点（最早数据点）外推，而非从当前值外推，导致预测值严重偏离实际。

**修复**：预测公式改为 `predicted_value = current_value + slope × hours`，从最新的传感器读数开始外推。

### 标准偏差计算修正

**问题**：使用总体标准偏差（除以 n）而非样本标准偏差（除以 n-1），导致异常检测阈值偏窄。

**修复**：异常检测改为使用样本标准偏差（Bessel 校正），方差计算为 `Σ(xi - x̄)² / (n - 1)`。

### 决策引擎双向趋势修正

**问题**：决策引擎仅处理上升趋势（`increasing`），忽略了下降趋势（如压力下降、流量减少等同样需要关注的情况）。

**修复**：决策逻辑现在同时处理 `increasing` 和 `decreasing` 两种趋势方向，并支持上限和下限阈值穿越预测。

### 中文实体解析修正

**问题**：中文工业术语（如"冷却水泵"、"振动速度"）在实体解析时被按单字分词，无法正确匹配设备注册中心中的实体。

**修复**：新增基于字典的中文分词器，内置工业术语词典，支持"冷却水泵"、"轴承磨损"、"振动速度"等复合词的正确分词。

### 中文通信平台连接器修正

**问题**：企业微信、钉钉、飞书的 `listen()` 方法为空操作（no-op），实际不会启动 Webhook 服务器接收消息。

**修复**：三个连接器的 `listen()` 现在启动真实的 Webhook HTTP 服务器，可以接收和处理来自平台的消息回调。

### 工单 ID 碰撞修正

**问题**：自动生成的工单 ID（如 `WO-AUTO-20260420143000`）仅基于时间戳，在高并发或时钟回拨时可能产生碰撞。

**修复**：工单 ID 增加 UUID4 后缀（如 `WO-AUTO-20260420143000-a1b2c3d4`），大幅降低碰撞概率。

---

## 📄 许可证

本项目采用 **Apache License 2.0** 许可证 — 详见 [LICENSE](LICENSE) 文件。

---

## 📚 相关文档

| 文档 | 说明 |
|-----|------|
| [README_EN.md](README_EN.md) | 英文文档 |
| [CHANGELOG.md](CHANGELOG.md) | 变更日志 |
| [CONTRIBUTING.md](CONTRIBUTING.md) | 贡献指南 |
| [架构文档](docs/architecture.md) | 详细架构设计 |
| [领域模型文档](docs/domain.md) | 领域模型完整参考 |
| [MCP 服务器](docs/mcp-server.md) | MCP 协议集成指南 |
| [部署指南](docs/deployment/) | Docker、systemd、安全等 |
| [迁移指南](docs/migration/v0.2-to-v0.3.md) | v0.2 → v0.3 升级 |

---

<div align="center">
  <strong>双安 —— 让工业设备维护更智能</strong>
  <br><br>
  联系我：2229029156@qq.com
</div>

