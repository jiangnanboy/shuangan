<div align="center">
  <picture>
    <img alt="ShuangAn Logo" src="docs/assets/shuangan-logo.svg" height="220">
  </picture>
  <h1>ShuangAn (双安)</h1>
  <p><strong>Open-Source AI Framework for Industrial Predictive Maintenance</strong></p>
  <p>
    <a href="#-installation">Install</a> ·
    <a href="#-quick-start">Quick Start</a> ·
    <a href="#-architecture-overview">Architecture</a> ·
    <a href="#-domain-models">Models</a> ·
    <a href="#-connector-ecosystem">Connectors</a> ·
    <a href="#-autonomous-monitoring">Autonomous</a> ·
    <a href="#-mcp-server">MCP</a> ·
    <a href="#-deployment">Deploy</a>
  </p>
  <br>
  <p>
    <a href="README.md">简体中文</a>
  </p>
  <br>
</div>

---

## 📋 Table of Contents

1. [About](#-about)
2. [Feature Highlights](#-feature-highlights)
3. [Architecture Overview](#-architecture-overview)
4. [Installation](#-installation)
5. [Quick Start](#-quick-start)
6. [Configuration Guide](#-configuration-guide)
7. [Domain Models](#-domain-models)
8. [Connector Ecosystem](#-connector-ecosystem)
9. [Autonomous Monitoring](#-autonomous-monitoring)
10. [MCP Server](#-mcp-server)
11. [Deployment](#-deployment)
12. [Development Guide](#-development-guide)
13. [v0.3.0 Bug Fixes](#-v030-bug-fixes)
14. [License](#-license)

---

## 🎯 About

**ShuangAn (双安)** is an open-source Python framework for building AI agents specialized in industrial predictive maintenance, optimized for Chinese industrial environments. Built on LLM technology and a five-layer architecture, it addresses three core pain points in industrial equipment maintenance:

1. **Knowledge transfer** — Convert experienced engineers' know-how into searchable knowledge bases
2. **Downtime reduction** — Predict equipment failures before they happen and auto-generate maintenance work orders
3. **System integration** — Unified access to CMMS, IoT, knowledge bases, communication platforms, and more

### Key Advantages

| Feature | Description |
|---------|-------------|
| **Five-layer architecture** | Clear separation of concerns; each layer can be replaced independently |
| **China-optimized** | Full support for Chinese LLMs (Qwen, Wenxin, Zhipu, Hunyuan, DeepSeek), communication platforms (WeChat, DingTalk, Feishu), and national standards (GB/T) |
| **Flexible & extensible** | Custom connectors, workflows, and prompts with automatic capability discovery |
| **Production-ready** | Comprehensive test coverage, observability, sandbox mode, and MCP protocol support |

### Web Console (ShuangAn Console)

The `web/` directory ships a complete multi-tenant web console (FastAPI backend + React frontend). It gives developers a visual entry point into the framework, and non-developers a ready-to-use maintenance tool:

| Capability | Description |
|---|---|
| Multi-tenant IAM | Organization / Member / Role (owner/admin/member/viewer), sign-up/login, JWT, invites |
| Agent gateway | Sessions, SSE message stream, two-turn propose-confirm for writes, persisted history |
| Connector manager | Tenant CRUD / test connection, encrypted credentials, auto-inject CMMS into the chat agent |
| Model manager | Per-tenant model settings: local Ollama or one unified online entry (Base URL + API key + model name) for any OpenAI-compatible provider (DeepSeek / Qwen etc., with one-click official-endpoint fill), encrypted keys, one-click test, overrides the global default LLM |
| Ops dashboard | Assets / work orders / spare parts / alerts lists & details (direct CMMS reads, no LLM required) |
| Monitoring | System health, tenant usage, session audit replay, cost estimate (platform allow-list) |
| Production | Docker Compose stack, nginx/HTTPS, secrets management, UI zh/EN toggle |

API & milestones: `web/README.md`. Deployment guide: `web/deploy/README.md`. Milestones P0-P8 complete (incl. tenant model settings, org admin, self-registration & password recovery); console backend tests: 64 passing.

### 🖼️ Console UI Tour (screenshots)

A typical flow — an **owner creates an organization** and **ordinary members join by self-registration**. Screenshots come from a local demo instance (sample names only).

**① Sign-up / Sign-in entry** — register on first use, or log in with an existing account; use “forgot password” to request a reset link.

![01 Login page](docs/screens/01-login.png)

**② Register and create an organization (admin)** — fill in organization name, full name, email and password, then click “Create organization & start”. The registrant automatically becomes the organization owner (admin).

![02 Register & create org](docs/screens/02-register-org.png)

**③ Admin console** — owners/admins get the full navigation: **Chat / Dashboard / Organization Admin**, covering conversational Q&A, the ops dashboard and back-office configuration.

![03 Admin console](docs/screens/03-console-admin.png)

**④ Organization Admin · Members & roles** — on “Organization Admin → Members” you can list members, change roles, reset passwords and generate invite links. Tick “Allow self-registration” so new users can join as plain members without an invite — this is how ordinary colleagues enter the system.

![04 Members admin](docs/screens/04-org-members.png)

**⑤ Ordinary member joins by self-registration** — once open registration is on, the sign-up page shows the “Organization to join” selector pre-set to your org; fill in the details and click “Register & join”.

![05 Register & join](docs/screens/05-register-join.png)

**⑥ Ordinary member console** — members only see **Chat / Dashboard** (no “Organization Admin” entry). Daily use happens here: ask questions and view maintenance data. Back-office management stays with admins, so members need no admin operations.

![06 Member console](docs/screens/06-console-member.png)

**⑦ Forgot password** — submit the account email to request a reset link (valid for 2 hours); if SMTP is not configured, an admin can generate a reset link directly from the Members page.

![07 Forgot password](docs/screens/07-forgot-password.png)

---

## ✨ Feature Highlights

### 🔧 Predictive Maintenance

| Feature | Description |
|---------|-------------|
| **Sensor data ingestion** | MQTT and OPC UA industrial protocols for real-time vibration, temperature, and pressure data |
| **Trend prediction** | Linear regression-based sensor trend analysis with threshold crossing time and confidence |
| **Anomaly detection** | Z-score-based statistical anomaly detection for out-of-range sensor readings |
| **Autonomous decision engine** | Auto-decide based on predictions: alarm → notify → work order → escalate |
| **Predictive work orders** | Automatically generate predictive maintenance work orders before failures occur |
| **Automated workflows** | End-to-end pipeline: sensor alarm → diagnosis → work order → notification → scheduling |

### 🏭 Industrial Maintenance Expert

| Feature | Description |
|---------|-------------|
| **Equipment management** | ISO 14224 + GB/T aligned, 8 asset types, A/B/C criticality rating |
| **Failure mode identification** | Automatic matching of ISO 14224 and GB failure codes |
| **Smart work order management** | 4 work order types (corrective, preventive, predictive, improvement) with full lifecycle |
| **Spare parts tracking** | Inventory management, reorder point tracking, compatibility matching |

### 🤖 AI-Powered Q&A

| Feature | Description |
|---------|-------------|
| **Natural language dialog** | Chat about maintenance issues in Chinese (or English) |
| **RAG-augmented retrieval** | Retrieve answers from equipment manuals, work orders, and procedures |
| **Multi-LLM support** | 100+ LLM providers via LiteLLM, including Chinese models |
| **Chinese entity resolution** | Dictionary-based Chinese tokenization for industrial terms with precise entity matching |

---

## 🏗️ Architecture Overview

ShuangAn uses a **five-layer architecture** where each layer has a single responsibility and communicates with adjacent layers through stable contracts. Layers can be replaced or extended independently.

```
┌─────────────────────────────────────────────────────────────────────────────┐
│  Layer 1: Channel Layer                                                     │
│  ┌─────────────────────────────────────────────────────────────────────┐    │
│  │  WeChat • DingTalk • Feishu • Slack • Telegram • Email • MCP Server │    │
│  └─────────────────────────────────────────────────────────────────────┘    │
└─────────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  Layer 2: Agent Runtime                                                     │
│  ┌─────────────────────────────────────────────────────────────────────┐    │
│  │  • Entity Resolver — Chinese industrial term tokenization            │    │
│  │  • Context Gathering — async parallel connector calls                │    │
│  │  • LLM Loop — tool calling                                          │    │
│  │  • Workflow Engine                                                   │    │
│  └─────────────────────────────────────────────────────────────────────┘    │
└─────────────────────────────────────────────────────────────────────────────┘
                                      │
          ┌───────────────────────────┼───────────────────────────┐
          ▼                           ▼                           ▼
┌──────────────────────┐  ┌───────────────────────┐  ┌─────────────────────────┐
│  Layer 3: Domain     │  │  Layer 4: LLM         │  │  Layer 5: Connector     │
│  Models              │  │  Abstraction          │  │  Ecosystem              │
│  ┌────────────────┐  │  │  ┌─────────────────┐  │  │  ┌───────────────────┐  │
│  │ Asset          │  │  │  │  LiteLLM         │  │  │  │ CMMS             │  │
│  │ WorkOrder      │  │  │  │  100+ Providers  │  │  │  │ IoT / Sensors    │  │
│  │ Alarm          │  │  │  │  China LLMs      │  │  │  │ Docs / Knowledge │  │
│  │ FailureMode    │  │  │  └─────────────────┘  │  │  │ Comms            │  │
│  │ MaintenancePlan│  │  │                       │  │  │ Calendar         │  │
│  │ SparePart      │  │  │                       │  │  └───────────────────┘  │
│  └────────────────┘  │  │                       │  │                         │
└──────────────────────┘  └───────────────────────┘  └─────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  Observability — Logging + Tracing + Cost                                   │
│  • structlog    • ActionTracer    • Cost Tracking                           │
└─────────────────────────────────────────────────────────────────────────────┘
```

### Data Flow Example

```
User message: "P-201 pump vibration is high"
    │
    ▼
Channel Layer (DingTalk / CLI / WeChat)
    │  IncomingMessage { text, chat_id }
    ▼
Agent.handle_message()
    │
    ├─► EntityResolver.resolve("P-201 pump vibration is high")
    │   └── matches Asset(id="P-201")  [Chinese tokenization → exact match]
    │
    ├─► _gather_context() — parallel connector calls
    │   ├── CMMS.read_work_orders(asset_id="P-201")  → 3 work orders
    │   ├── CMMS.read_spare_parts(asset_id="P-201")   → 2 spare parts
    │   └── DocumentStore.search("vibration high", asset_id="P-201")  → 2 manual excerpts
    │
    ├─► _build_messages() — inject context into system prompt
    │
    ├─► _llm_loop() — LLM calls with built-in tools
    │   ├── LLM may call tools (search_assets, read_work_orders, …)
    │   └── Final text response
    │
    ▼
Response → Channel → User
```

---

## 📦 Installation

### Minimal Install

```bash
pip install shuangan-ai
```

### Selective Install

```bash
# LLM support (recommended)
pip install shuangan-ai[litellm]

# MQTT sensors
pip install shuangan-ai[mqtt]

# OPC UA sensors
pip install shuangan-ai[opcua]

# Chinese communication platforms (WeChat, DingTalk, Feishu)
pip install shuangan-ai[chinese-chat]

# Combine features
pip install shuangan-ai[litellm,mqtt,opcua,chinese-chat]
```

### Full Install

```bash
pip install shuangan-ai[all]
```

> **Python version requirement**: >=3.11

---

## 🚀 Quick Start

### Option 1: YAML Configuration (Recommended)

Create `config.yaml`:

```yaml
plant:
  name: "Shanghai Chemical Plant No.1"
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

sandbox: true  # Read-only mode (no work order creation)
```

Start the agent:

```python
from shuangan import Agent

agent = Agent.from_config("config.yaml")
await agent.start()
```

### Option 2: Programmatic Creation

```python
from shuangan import Agent, Plant, Asset, AssetType
from shuangan.connectors.comms.dingtalk import DingTalkConnector

plant = Plant(name="Shanghai Chemical Plant No.1")
dingtalk = DingTalkConnector(
    webhook="https://oapi.dingtalk.com/robot/send?access_token=xxx",
    secret="SECxxx"
)

agent = Agent(plant=plant)
await agent.add_channel(dingtalk)
await agent.start()
```

### Option 3: CLI Quick Experience

```bash
cd examples/quickstart

# Use local Ollama (free, no API keys needed)
python agent.py --llm ollama:llama3

# Or use Qwen (recommended for China)
export DASHSCOPE_API_KEY="your API key"
python agent_cn.py --llm qwen:qwen-plus
```

---

## 🔧 Configuration Guide

### LLM Configuration

ShuangAn supports 100+ LLM providers via LiteLLM, with Chinese models working out of the box:

| Provider | Config String | Environment Variable |
|----------|--------------|---------------------|
| **Qwen** (Alibaba Cloud) | `qwen:qwen-plus` | `DASHSCOPE_API_KEY` |
| **Wenxin** (Baidu) | `wenxin:ernie-4.0` | `QIANFAN_API_KEY` + `QIANFAN_SECRET_KEY` |
| **Zhipu AI** | `zhipu:glm-4` | `ZHIPUAI_API_KEY` |
| **Tencent Hunyuan** | `hunyuan:hunyuan-pro` | `TENCENTCLOUD_SECRET_ID` + `TENCENTCLOUD_SECRET_KEY` |
| **DeepSeek** | `deepseek:deepseek-chat` | `DEEPSEEK_API_KEY` |
| **Ollama** | `ollama:llama3:8b` | No API key needed |

Switching providers is one line:

```python
# Switch from OpenAI to Qwen
agent = Agent(llm="qwen:qwen-plus")

# Switch to Ollama (local, free)
agent = Agent(llm="ollama:llama3:8b")
```

### Communication Platform Configuration

#### WeChat Work

```python
from shuangan.connectors.comms.wechat import WeChatConnector

connector = WeChatConnector(
    corpid="Enterprise ID",
    corpsecret="Application Secret",
    agentid="Application Agent ID",
)
```

#### DingTalk

```python
from shuangan.connectors.comms.dingtalk import DingTalkConnector

connector = DingTalkConnector(
    webhook="https://oapi.dingtalk.com/robot/send?access_token=xxx",
    secret="SECxxx",
)
```

#### Feishu

```python
from shuangan.connectors.comms.feishu import FeishuConnector

connector = FeishuConnector(
    app_id="Application ID",
    app_secret="Application Secret",
)
```

### Sandbox Mode

For development and testing, enable sandbox mode to prevent accidental writes:

```yaml
sandbox: true  # Read-only: write actions are logged but not executed
```

```python
agent = Agent(plant=plant, sandbox=True)
```

### Environment Variables

All sensitive configuration supports environment variable substitution using `${VAR_NAME}` syntax in YAML:

```yaml
llm:
  api_key: "${QWEN_API_KEY}"

channels:
  - type: dingtalk
    webhook: "${DINGTALK_WEBHOOK}"
    secret: "${DINGTALK_SECRET}"
```

---

## 📊 Domain Models

All domain models are fully aligned with **ISO 14224** (international reliability and maintenance data standard) and Chinese **GB/T** national standards.

### Asset

```python
from shuangan.domain import Asset, AssetType, Criticality
from datetime import date

asset = Asset(
    id="P-201",
    name="Cooling Water Pump",
    type=AssetType.ROTATING_EQUIPMENT,
    location="Production Workshop A",
    manufacturer="Grundfos",
    model="CR 32-2",
    serial_number="SN-123456",
    install_date=date(2022, 3, 15),
    criticality=Criticality.A,           # A/B/C criticality rating
    equipment_class_code="PU",            # ISO 14224 equipment code
    gb_equipment_code="21101",            # GB/T 35249 equipment code
    gb_standard_ref=["GB/T 35249", "GB/T 40639"],  # Related national standards
)
```

**Supported asset types** (8):

| AssetType | Description |
|-----------|-------------|
| `ROTATING_EQUIPMENT` | Rotating equipment (pumps, compressors, fans, etc.) |
| `STATIC_EQUIPMENT` | Static equipment (vessels, heat exchangers, piping, etc.) |
| `ELECTRICAL` | Electrical equipment (motors, switchgear, etc.) |
| `INSTRUMENTATION` | Instrumentation (sensors, transmitters, etc.) |
| `PIPING` | Piping systems |
| `CIVIL_STRUCTURE` | Civil structures |
| `SAFETY_SYSTEM` | Safety systems |
| `AUXILIARY` | Auxiliary systems |

### WorkOrder

```python
from shuangan.domain import WorkOrder, WorkOrderType, WorkOrderStatus, Priority

wo = WorkOrder(
    id="WO-2024-001-abc12345",   # UUID4 suffix for collision resistance
    type=WorkOrderType.PREDICTIVE,  # Corrective/Preventive/Predictive/Improvement
    priority=Priority.HIGH,
    asset_id="P-201",
    description="Predictive maintenance based on vibration analysis",
)
```

**Work order lifecycle**:

```
CREATED → ASSIGNED → IN_PROGRESS → COMPLETED → CLOSED
                                                     ↘ CANCELLED
```

### Alarm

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

### FailureMode

```python
from shuangan.domain import FailureMode

fm = FailureMode(
    id="FM-BEAR-WEAR-01",
    name="Bearing Wear",
    iso_code="BPFD",        # ISO 14224 failure code
    gb_code="0401",         # GB/T 40641 failure code
    description="Performance degradation due to inner/outer race bearing wear",
)
```

### MaintenancePlan

```python
from shuangan.domain import MaintenancePlan

plan = MaintenancePlan(
    id="MP-2024-001",
    asset_id="P-201",
    name="Quarterly Lubrication Maintenance",
    interval_days=90,
    interval_hours=2160,
)
```

**Supported interval units**: `days`, `weeks`, `months`, `hours`

### SparePart

```python
from shuangan.domain import SparePart

part = SparePart(
    id="SP-SKF-6312",
    name="Deep Groove Ball Bearing 6312-2RS1",
    sku="SKF-6312-2RS1",
    quantity_on_hand=3,
    reorder_point=2,
    compatible_assets=["P-201", "P-202"],
)
```

---

## 🔌 Connector Ecosystem

### CMMS Connectors

| Connector | Description | Capabilities |
|-----------|-------------|-------------|
| `GenericCmmsConnector` | Generic REST CMMS (zero-Python mapping, YAML config) | Assets, work orders, spare parts, failure modes |
| `SapPmConnector` | SAP PM OData (S/4HANA) | Assets, work orders, spare parts (BOM) |
| `MaximoConnector` | IBM Maximo OSLC/JSON | Assets, work orders, spare parts, failure codes |
| `UpKeepConnector` | UpKeep REST v2 | Assets, work orders, spare parts |
| `ExcelCsvConnector` | Excel/CSV files (YAML schema mapping + file watcher) | Assets, work orders, spare parts |
| `GenericSqlConnector` | SQL databases (PostgreSQL, SQL Server, SQLite, DB2) | Assets, work orders |

### IoT Connectors

| Connector | Description | Capabilities |
|-----------|-------------|-------------|
| `MqttConnector` | MQTT pub/sub (JSON, Sparkplug B, raw payloads) | Sensor data, alarms |
| `OpcUaConnector` | OPC UA client (subscription-based monitoring, security policies) | Sensor data, alarms |
| `SimulatedSensorConnector` | Simulated sensors (for development/testing) | Sensor data |

### Document / Knowledge Connectors

| Connector | Description | Recommended Use Case |
|-----------|-------------|---------------------|
| `DocumentStoreConnector` | Standard document RAG (ChromaDB + LangChain) | Simple applications, quick start |
| `RAGForgeConnector` | RAGForge local (smart chunking, reranking, zero dependencies) | Medium scale |
| `QdrantRAGForgeConnector` | Qdrant vector search + RAGForge (hybrid search, persistent) | **Production recommended** |

### Communication Connectors

| Connector | Description |
|-----------|-------------|
| `WeChatConnector` | WeChat Work |
| `DingTalkConnector` | DingTalk (Webhook mode) |
| `FeishuConnector` | Feishu (Lark) |
| `SlackConnector` | Slack (Socket Mode) |
| `TelegramConnector` | Telegram Bot |
| `EmailConnector` | Email (SMTP/IMAP + Gmail API) |

### Calendar Connectors

| Connector | Description |
|-----------|-------------|
| `GoogleCalendarConnector` | Google Calendar (OAuth2 + service account) |
| `OutlookCalendarConnector` | Microsoft 365 / Outlook (MSAL) |
| `ICalConnector` | iCal `.ics` files and URLs |
| `DingTalkCalendarConnector` | DingTalk Calendar |
| `FeishuCalendarConnector` | Feishu Calendar |

### Connector Capability Declaration

Connectors declare available features via the `Capability` enum. The Agent runtime auto-discovers and enables corresponding LLM tools:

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

## 🤖 Autonomous Monitoring

ShuangAn provides a complete autonomous monitoring module (`shuangan.autonomous`) for continuous predictive maintenance without human intervention.

### Core Components

| Component | Description |
|-----------|-------------|
| `AutonomousMonitor` | Autonomous monitor — continuously polls sensors, runs predictions, executes decisions |
| `TrendPredictor` | Trend predictor — linear regression trend analysis, threshold crossing prediction, anomaly detection |
| `DecisionEngine` | Decision engine — auto-decides based on predictions (alarm/work order/notification/escalation) |

### Usage Example

```python
from shuangan.autonomous import AutonomousMonitor

monitor = AutonomousMonitor(
    sensor_connector=sensors,
    cmms_connector=cmms,
    comms_connector=dingtalk,
    check_interval_seconds=300,     # Check every 5 minutes
    asset_ids=["P-201", "COMP-301"],  # Assets to monitor
    parameters=["vibration_velocity_mm_s", "temperature_c"],  # Parameters to watch
    thresholds={
        "P-201": {"vibration_velocity_mm_s": 7.1},
    },
)

# Start autonomous monitoring
await monitor.start()

# ... runs continuously ...

# Stop monitoring
await monitor.stop()
```

### Decision Rules

| Severity | Estimated Threshold Crossing | Auto Action |
|----------|----------------------------|-------------|
| **CRITICAL** | ≤ 24 hours | Immediate work order + urgent notification |
| **WARNING** | ≤ 72 hours | Work order + alarm notification |
| **DEGRADING** | ≤ 168 hours (7 days) | Notification + schedule maintenance |
| **MONITOR** | Trend worsening but not urgent | Increase monitoring frequency |
| **NORMAL** | No risk | Log only |

### Trend Prediction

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
    threshold=7.1,  # Upper threshold
)

print(f"Trend direction: {prediction.trend_direction}")          # increasing
print(f"Current value: {prediction.current_value:.1f}")          # 6.8
print(f"24h prediction: {prediction.predicted_value_24h:.1f}")  # Extrapolated from current
print(f"Threshold crossing: {prediction.threshold_crossing_time}")
print(f"Confidence: {prediction.confidence}")                    # high/medium/low
print(f"Recommendation: {prediction.recommendation}")
```

---

## 🔌 MCP Server

Expose ShuangAn's connector capabilities to AI tools like Claude Desktop and Cursor via the [Model Context Protocol](https://modelcontextprotocol.io/).

### Install & Start

```bash
pip install shuangan-ai[mcp]
python -m shuangan.mcp --config config.yaml --port 8000
```

### Transport Modes

| Mode | Description | Recommended Use Case |
|------|-------------|---------------------|
| `stdio` | Standard input/output | IDE integration (Claude Desktop, Cursor) |
| `streamable-http` | HTTP SSE | Multi-client deployment |

### Features

- **Auto tool registration** — MCP tools generated from connector capabilities
- **Resource exposure** — Asset details, work orders, failure taxonomy, capability self-description (`shuangan://v1/capabilities`)
- **Built-in prompts** — Diagnosis, preventive planning, history summary
- **Authentication** — Static bearer token with extensible `TokenVerifier` for Vault/AKV integration

---

## 🚢 Deployment

### Docker

```bash
# One-command startup with docker-compose (includes ChromaDB + Mock CMMS)
cd deploy/docker
docker-compose up
```

The `docker-compose.yml` includes:
- **shuangan** — Agent service
- **ChromaDB** — Vector database
- **mock-cmms** — Simulated CMMS service

### systemd

For bare-metal / VM production deployments:

```bash
# View configuration
ls deploy/systemd/
# shuangan.service  — systemd service unit
# shuangan.env.example — Environment variable template

# Copy and edit environment variables
cp deploy/systemd/shuangan.env.example /etc/shuangan/shuangan.env

# Enable and start service
sudo systemctl enable shuangan
sudo systemctl start shuangan
```

The systemd service unit includes security hardening: `ProtectSystem=strict`, `NoNewPrivileges`, dedicated user/group.

### Environment Variables

| Variable | Description | Required |
|----------|-------------|----------|
| `QWEN_API_KEY` | Qwen API key | When using Qwen |
| `DASHSCOPE_API_KEY` | DashScope API key | Same as above |
| `DINGTALK_WEBHOOK` | DingTalk Webhook URL | When using DingTalk |
| `DINGTALK_SECRET` | DingTalk signing secret | Same as above |
| `CMMS_URL` | CMMS service URL | When using REST CMMS |
| `CMMS_TOKEN` | CMMS auth token | Same as above |

See `deploy/systemd/shuangan.env.example` for the complete list.

---

## 🛠️ Development Guide

### Local Development Setup

```bash
# Clone the project
git clone https://github.com/jiangnanboy/shuangan.git
cd shuangan

# Install dev dependencies
pip install -e ".[dev,test,docs,litellm,all]"

# Run tests
pytest tests/

# Format code
ruff format
ruff check

# Type check
mypy src/shuangan
```

### Create a Custom Connector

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
        # Implement your CMMS read logic
        return []

    async def health_check(self) -> ConnectorHealth:
        return ConnectorHealth(ok=True, message="Healthy")
```

See [Custom Connector Development Guide](docs/connectors/custom.md) for details.

### Project Structure

```
src/shuangan/
├── agent/                  # Agent Runtime
│   ├── runtime.py          # Core Agent loop
│   ├── entity_resolver.py  # Entity resolution (incl. Chinese tokenization)
│   └── prompts.py          # Prompt templates
├── autonomous/             # Autonomous monitoring
│   ├── monitor.py          # Autonomous monitor
│   ├── predictor.py        # Trend predictor
│   └── decision_engine.py  # Decision engine
├── domain/                 # Domain models
│   ├── asset.py            # Equipment / Assets
│   ├── work_order.py       # Work Orders
│   ├── alarm.py            # Alarms
│   ├── failure_mode.py     # Failure Modes
│   ├── maintenance_plan.py # Maintenance Plans
│   ├── spare_part.py       # Spare Parts
│   ├── plant.py            # Plant hierarchy
│   ├── calendar.py         # Calendar events
│   └── services/           # Domain services
├── llm/                    # LLM abstraction
│   ├── provider.py         # LiteLLM bridge
│   └── tools.py            # Tool definitions
├── connectors/             # Connector ecosystem
│   ├── cmms/               # CMMS connectors
│   ├── iot/                # IoT connectors
│   ├── docs/               # Document/knowledge connectors
│   ├── comms/              # Communication connectors
│   ├── calendar/           # Calendar connectors
│   └── sql/                # SQL connectors
├── config/                 # Configuration system
│   ├── schema.py           # Config schema
│   └── loader.py           # YAML + env var loading
├── workflows/              # Workflow engine
│   ├── engine.py           # Workflow engine
│   └── builtins/           # Built-in workflows
├── mcp/                    # MCP Server
│   ├── server.py           # FastMCP server
│   ├── tools.py            # Tool registration
│   ├── resources.py        # Resource exposure
│   ├── prompts.py          # Prompts
│   └── auth.py             # Authentication
├── observability/          # Observability
│   ├── logging.py          # structlog config
│   ├── tracing.py          # ActionTracer
│   └── cost.py             # Cost tracking
├── introspect/             # Framework self-description (describe / capabilities)
├── cli.py                  # `shuang` CLI entry point (`shuang describe`)
└── exceptions.py           # Exception hierarchy
```

---

## 🆕 v0.3.1 Updates

This release syncs the latest upstream enhancements while keeping all ShuangAn localizations (Chinese tokenization, GB/T standard fields, WeChat/DingTalk/Feishu connectors, etc.):

| Area | New feature |
|------|-------------|
| Self-description | New `shuang.introspect` package plus the `shuang describe` / `shuang describe --json` CLI (available after install), printing the connectors × capabilities matrix and extension seams; a new MCP resource `shuangan://v1/capabilities` exposes the same contract — CLI, MCP and generated docs stay byte-identical |
| Write safety / sandbox | Calendar create/delete, MQTT publish and Telegram/Slack/Email `send_message` are now gated by `sandbox_aware`; fixed a sandbox write-bypass in the raw MCP vendor tools |
| Local work-order persistence | Generic CMMS `work_orders.json` is written atomically (temp file + replace) under a serializing lock, with idempotent creation on the same ID and rollback on persist failure; strict re-validation on reload (GB fields / `dict_to_asset` path preserved) |
| SAP PM hardening | Idempotent single refresh-and-retry on CSRF 403 challenges; unbounded BOM fetches are refused (OOM guard); a 50,000-row safety cap on OData reads; connect-time warning when `bom_equipment_field` is unset |
| LLM compatibility | `complete()` / `complete_with_tools()` default to `drop_params=True` for reasoning models such as o1/o3/gpt-5 (local retry wrapper retained) |
| File watcher | Trailing-edge debounce (fires after the save burst settles), filtering of `opened`/`closed_no_write` read events, `cancel()` / `drain()` lifecycle, and callback error isolation |
| Engineering | `CliChannel` moved to `shuangan.connectors.comms.cli` (old import paths stay compatible); `__version__` now reads the installed distribution metadata; MCP prompts gained a capability-honesty guard |

See [CHANGELOG.md](CHANGELOG.md) for the full list of changes.

---

## 🩹 v0.3.0 Bug Fixes

### Trend Prediction Formula Fix

**Issue**: Trend prediction extrapolated from the regression origin (earliest data point) instead of the current value, causing predictions to severely deviate from reality.

**Fix**: Prediction formula changed to `predicted_value = current_value + slope × hours`, extrapolating from the latest sensor reading.

### Standard Deviation Fix

**Issue**: Used population standard deviation (dividing by n) instead of sample standard deviation (dividing by n-1), causing anomaly detection thresholds to be too narrow.

**Fix**: Anomaly detection now uses sample standard deviation (Bessel's correction), with variance calculated as `Σ(xi - x̄)² / (n - 1)`.

### Decision Engine Bidirectional Trend Fix

**Issue**: The decision engine only handled increasing trends, ignoring decreasing trends (e.g., pressure drops, flow reductions that also require attention).

**Fix**: Decision logic now handles both `increasing` and `decreasing` trend directions, with support for both upper and lower threshold crossing predictions.

### Chinese Entity Resolution Fix

**Issue**: Chinese industrial terms (e.g., "冷却水泵", "振动速度") were tokenized character by character during entity resolution, preventing correct matching against the asset registry.

**Fix**: Added a dictionary-based Chinese tokenizer with a built-in industrial terminology dictionary, supporting correct segmentation of compound words like "冷却水泵", "轴承磨损", "振动速度".

### Chinese Communication Connector Fix

**Issue**: The `listen()` methods of WeChat, DingTalk, and Feishu connectors were no-ops — they didn't actually start webhook servers to receive messages.

**Fix**: All three connectors' `listen()` methods now start real webhook HTTP servers that can receive and process message callbacks from their respective platforms.

### Work Order ID Collision Fix

**Issue**: Auto-generated work order IDs (e.g., `WO-AUTO-20260420143000`) were based solely on timestamps, which could collide under high concurrency or clock skew.

**Fix**: Work order IDs now include a UUID4 suffix (e.g., `WO-AUTO-20260420143000-a1b2c3d4`), significantly reducing collision probability.

---

## 📄 License

This project is licensed under the **Apache License 2.0** — see the [LICENSE](LICENSE) file for details.

---

## 📚 Documentation

| Document | Description |
|----------|-------------|
| [README.md](README.md) | Chinese documentation (primary) |
| [CHANGELOG.md](CHANGELOG.md) | Changelog |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Contribution guide |
| [Architecture](docs/architecture.md) | Detailed architecture design |
| [Domain Models](docs/domain.md) | Complete domain model reference |
| [MCP Server](docs/mcp-server.md) | MCP protocol integration guide |
| [Deployment](docs/deployment/) | Docker, systemd, security, etc. |
| [Migration Guide](docs/migration/v0.2-to-v0.3.md) | v0.2 → v0.3 upgrade |

---

<div align="center">
  <strong>ShuangAn — Smarter Industrial Maintenance Made Simple</strong>
  <br><br>
  contact me:2229029156@qq.com
</div>

