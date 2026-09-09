# ShuangAn (双安) - 完整使用手册

**版本**: 0.3.0
**日期**: 2026-06-23

---

## 目录

1. [安装与配置](#1-安装与配置)
2. [快速开始](#2-快速开始)
3. [核心概念](#3-核心概念)
4. [Agent 使用详解](#4-agent-使用详解)
5. [连接器对接指南](#5-连接器对接指南)
6. [工作流定义与执行](#6-工作流定义与执行)
7. [LLM 配置](#7-llm-配置)
8. [自主预测性维护](#8-自主预测性维护)
9. [预测性维护实战](#9-预测性维护实战)
10. [API 参考](#10-api-参考)
11. [故障排查](#11-故障排查)
12. [Web 控制台使用指南](#12-web-控制台使用指南)

---

## 1. 安装与配置

### 1.1 环境要求

- **Python**: 3.11+
- **操作系统**: Windows / Linux / macOS
- **可选**: Ollama (本地LLM) / Docker

### 1.2 安装方式

#### 方式一：pip 安装（推荐）

```bash
# 基础安装
pip install shuangan-ai

# 完整安装（含所有依赖）
pip install shuangan-ai[litellm,docs-rag,mqtt,opcua]

# 开发模式安装
pip install -e .
pip install -e . -i https://pypi.tuna.tsinghua.edu.cn/simple --trusted-host pypi.tuna.tsinghua.edu.cn

```

#### 方式二：从源码安装

```bash
git clone <repository-url>
cd shuangan
pip install -e .
```

### 1.3 验证安装

```bash
python -c "import shuangan; print(shuangan.__version__)"
```

### 1.4 环境变量配置

| 变量名 | 用途 | 示例 |
|--------|------|------|
| `OPENAI_API_KEY` | OpenAI GPT 模型 | `sk-...` |
| `DASHSCOPE_API_KEY` | 阿里云通义千问 | `sk-...` |
| `DEEPSEEK_API_KEY` | DeepSeek | `sk-...` |
| `ZHIPUAI_API_KEY` | 智谱AI | `...` |
| `QIANFAN_ACCESS_KEY` | 百度文心一言 | `...` |
| `TENCENTCLOUD_SECRET_KEY` | 腾讯混元 | `...` |

---

## 2. 快速开始

### 2.1 最简单的 Agent（5行代码）

```python
from shuangan import Agent, Plant
from shuangan.connectors.cmms import GenericCmmsConnector
from shuangan.connectors.comms.telegram import CliChannel

agent = Agent(
    name="维护助手",
    plant=Plant(name="示例工厂"),
    connectors=[GenericCmmsConnector(data_dir="examples/sample_data/cmms")],
    channels=[CliChannel()],
    llm="ollama:llama3",
)
agent.run()
```

### 2.2 运行示例

```bash
# 国内环境快速开始
python examples/quickstart/agent_cn.py --llm ollama:llama3

# 使用通义千问
python examples/quickstart/agent_cn.py --llm qwen:qwen-plus

# 使用 DeepSeek
python examples/quickstart/agent_cn.py --llm deepseek:deepseek-chat

# 启用 Qdrant + RAGForge
python examples/quickstart/agent_cn.py --qdrant
```

### 2.3 YAML 配置方式

创建 `shuangan.yaml`:

```yaml
name: "我的维护助手"
description: "工厂设备维护智能助手"

plant:
  name: "北方工厂"
  location: "北京"

llm:
  provider: "qwen:qwen-plus"
  temperature: 0.1

connectors:
  cmms:
    type: generic_cmms
    primary: true
    settings:
      data_dir: "./examples/sample_data/cmms"

  docs:
    type: document_store
    settings:
      paths: ["./examples/sample_data/manuals"]

channels:
  - type: cli

sandbox: true
```

运行:

```python
from shuangan import Agent
agent = Agent.from_config("shuangan.yaml")
agent.run()
```

---

## 3. 核心概念

### 3.1 五层架构

```
┌─────────────────────────────────────────┐
│  第1层: 客户端与通道 (Channels)           │
│  CLI · 微信 · 钉钉 · 飞书 · 邮件          │
├─────────────────────────────────────────┤
│  第2层: Agent 运行时                      │
│  实体解析 · 上下文收集 · LLM循环 · 工作流   │
├─────────────────────────────────────────┤
│  第3层: 领域模型 (Domain)                 │
│  Asset · WorkOrder · FailureMode · Alarm │
├─────────────────────────────────────────┤
│  第4层: LLM 抽象                          │
│  LiteLLM 桥接 · 100+ LLM 提供商           │
├─────────────────────────────────────────┤
│  第5层: 连接器生态 (Connectors)           │
│  CMMS · IoT · 文档 · 通信 · 日历          │
└─────────────────────────────────────────┘
```

### 3.2 核心实体

| 实体 | 说明 | 关键属性 |
|------|------|---------|
| `Asset` | 设备/资产 | id, name, type, criticality, location |
| `WorkOrder` | 工单 | id, type, priority, status, asset_id |
| `FailureMode` | 故障模式 | code, name, mechanism, typical_indicators |
| `Alarm` | 告警 | id, asset_id, severity, parameter, value |
| `SparePart` | 备件 | sku, name, stock_quantity, compatible_assets |
| `Plant` | 工厂 | name, location, assets |

### 3.3 工单状态流转

```
CREATED → ASSIGNED → IN_PROGRESS → COMPLETED → CLOSED
   ↑________↓
```

---

## 4. Agent 使用详解

### 4.1 创建 Agent

```python
from shuangan import Agent, Plant
from shuangan.connectors.cmms import GenericCmmsConnector
from shuangan.connectors.docs import DocumentStoreConnector
from shuangan.connectors.comms.telegram import CliChannel

agent = Agent(
    name="维护助手",
    description="设备维护智能助手",
    plant=Plant(name="工厂A", location="上海"),
    connectors=[
        GenericCmmsConnector(data_dir="./data/cmms"),
        DocumentStoreConnector(paths=["./data/manuals"]),
    ],
    channels=[CliChannel()],
    llm="qwen:qwen-plus",  # 或 deepseek:deepseek-chat
    sandbox=True,  # 沙盒模式（只读）
)
```

### 4.2 Agent 方法

| 方法 | 说明 | 示例 |
|------|------|------|
| `agent.run()` | 启动交互式CLI | `agent.run()` |
| `agent.start()` | 启动Agent（异步） | `await agent.start()` |
| `agent.stop()` | 停止Agent | `await agent.stop()` |
| `agent.process_message(msg)` | 处理单条消息 | `agent.process_message("P-201状态")` |

### 4.3 内置工具（LLM可调用）

| 工具名 | 功能 | 参数 |
|--------|------|------|
| `search_assets` | 搜索设备 | `query` |
| `get_asset_details` | 获取设备详情 | `asset_id` |
| `read_work_orders` | 读取工单 | `asset_id`, `status` |
| `create_work_order` | 创建工单 | `asset_id`, `type`, `priority`, `description` |
| `search_documents` | 搜索文档 | `query`, `asset_id` |
| `check_spare_parts` | 检查备件 | `asset_id`, `sku` |
| `diagnose_failure` | 故障诊断 | `asset_id`, `symptoms` |
| `get_maintenance_schedule` | 维护计划 | `asset_id` |
| `execute_workflow` | 执行工作流 | `workflow_name`, `event` |

### 4.4 沙盒模式 vs 生产模式

```python
# 沙盒模式（默认）- 只读操作
agent = Agent(..., sandbox=True)
# 效果：查询正常执行，创建/更新操作只记录日志不实际执行

# 生产模式 - 所有操作真实执行
agent = Agent(..., sandbox=False)
```

---

## 5. 连接器对接指南

### 5.1 CMMS 连接器

#### 本地文件模式（演示/测试）

```python
from shuangan.connectors.cmms import GenericCmmsConnector

cmms = GenericCmmsConnector(data_dir="./sample_data/cmms")
await cmms.connect()

# 读取数据
assets = await cmms.read_assets()
work_orders = await cmms.read_work_orders(asset_id="P-201")
spare_parts = await cmms.read_spare_parts(asset_id="P-201")
failure_modes = await cmms.read_failure_modes()

# 创建工单
from shuangan.domain.work_order import WorkOrder, WorkOrderType, Priority
wo = WorkOrder(
    id="WO-001",
    type=WorkOrderType.CORRECTIVE,
    priority=Priority.HIGH,
    asset_id="P-201",
    description="更换轴承",
)
await cmms.create_work_order(wo)
```

#### REST API 模式（生产环境）

```python
cmms = GenericCmmsConnector(
    url="https://cmms.example.com/api",
    auth={"type": "bearer", "token": "your_token"},
)
```

### 5.2 IoT 传感器连接器

#### 模拟传感器（演示）

```python
from shuangan.connectors.iot import SimulatedSensorConnector

sensors = SimulatedSensorConnector(data_dir="./sample_data/sensor_logs")
await sensors.connect()

# 获取最新读数
latest = await sensors.get_latest_reading("P-201")

# 获取趋势数据
trend = await sensors.get_related_readings("P-201")
```

#### MQTT（生产环境）

```python
from shuangan.connectors.iot import MqttConnector

mqtt = MqttConnector(
    broker="localhost",
    port=1883,
    topics=[
        {
            "topic": "plant/sensors/pump-201/vibration",
            "asset_id": "P-201",
            "parameter": "vibration_velocity",
            "threshold": 6.0,
            "unit": "mm/s",
            "payload_format": "json",
            "value_path": "data.value",
        },
    ],
)
await mqtt.connect()

# 订阅告警
async def on_alarm(alarm):
    print(f"告警: {alarm.asset_id} {alarm.parameter}={alarm.value}")

sub = await mqtt.subscribe(on_alarm)
```

#### OPC UA（生产环境）

```python
from shuangan.connectors.iot import OpcUaConnector

opcua = OpcUaConnector(
    endpoint="opc.tcp://plc-line1:4840",
    security_mode="None",
    subscriptions=[
        {
            "node_id": "ns=2;s=Pump.P201.Vibration",
            "asset_id": "P-201",
            "parameter": "vibration_velocity",
            "threshold": 6.0,
            "unit": "mm/s",
        },
    ],
)
```

### 5.3 文档/知识库连接器

#### 基础文档存储

```python
from shuangan.connectors.docs import DocumentStoreConnector

docs = DocumentStoreConnector(paths=["./manuals"])
await docs.connect()

# 搜索文档
results = await docs.search("轴承更换流程")
```

#### Qdrant + RAGForge（推荐）

```python
from shuangan.connectors.docs import QdrantRAGForgeConnector

docs = QdrantRAGForgeConnector(
    paths=["./manuals"],
    use_hybrid_search=True,      # 向量+BM25混合搜索
    use_reranking=True,          # 重排序
    use_query_rewriting=True,    # 查询重写
    language="zh",               # 中文优化
    qdrant_location=".qdrant_data",  # 本地持久化
)
```

### 5.4 通信平台连接器

#### 钉钉

```python
from shuangan.connectors.comms import DingTalkConnector

dingtalk = DingTalkConnector(
    app_key="your_app_key",
    app_secret="your_app_secret",
)
await dingtalk.send_message("user_id", "设备P-201需要维护")
```

#### 飞书

```python
from shuangan.connectors.comms import FeishuConnector

feishu = FeishuConnector(
    app_id="your_app_id",
    app_secret="your_app_secret",
)
```

#### 企业微信

```python
from shuangan.connectors.comms import WeChatConnector

wechat = WeChatConnector(
    corpid="your_corp_id",
    corpsecret="your_corp_secret",
    agentid="your_agent_id",
)
```

### 5.5 日历连接器

```python
from shuangan.connectors.calendar import CalendarConnector
from shuangan.connectors.calendar._dingtalk import DingTalkCalendar
from shuangan.connectors.calendar._feishu import FeishuCalendar
```

---

## 6. 工作流定义与执行

### 6.1 内置工作流

```python
from shuangan.workflows.builtins.alarm_to_workorder import alarm_to_workorder

# 工作流步骤：
# 1. analyze_alarm - 故障诊断
# 2. check_history - 查询历史
# 3. check_spare_parts - 检查备件
# 4. generate_work_order - 生成工单
# 5. notify_technician - 通知技术员
# 6. submit_work_order - 提交工单
```

### 6.2 自定义工作流

```python
from shuangan.workflows import Workflow, Step, Trigger, TriggerType, ErrorPolicy

my_workflow = Workflow(
    name="自定义维护流程",
    description="传感器告警处理流程",
    trigger=Trigger(
        type=TriggerType.ALARM,
        filter={"severity": ["warning", "critical"]},
    ),
    steps=[
        Step(
            "diagnose",
            action="failure_analyzer.diagnose",
            description="诊断故障",
            inputs={"asset_id": "{trigger.asset_id}"},
            on_error=ErrorPolicy.STOP,
        ),
        Step(
            "check_parts",
            action="cmms.read_spare_parts",
            description="检查备件",
            inputs={"asset_id": "{trigger.asset_id}"},
            on_error=ErrorPolicy.SKIP,
        ),
        Step(
            "create_wo",
            action="work_order_factory.create",
            description="创建工单",
            on_error=ErrorPolicy.STOP,
        ),
    ],
)
```

### 6.3 执行工作流

```python
from shuangan.workflows.engine import WorkflowEngine

engine = WorkflowEngine(
    registry=connector_registry,
    services={"failure_analyzer": analyzer},
    sandbox=True,
)

result = await engine.execute(
    my_workflow,
    trigger_event={
        "asset_id": "P-201",
        "parameter": "vibration_velocity",
        "value": 8.5,
        "severity": "warning",
    },
)

print(f"工作流执行结果: {result.success}")
for step in result.step_results:
    print(f"  {step.step_name}: {'成功' if step.success else '失败'}")
```

---

## 7. LLM 配置

### 7.1 支持的国内 LLM 提供商

| 提供商 | 标识 | 环境变量 | 推荐模型 |
|--------|------|---------|---------|
| 通义千问 | `qwen` | `DASHSCOPE_API_KEY` | `qwen:qwen-plus` |
| 文心一言 | `wenxin` | `QIANFAN_*` | `wenxin:ernie-4.0` |
| 智谱AI | `zhipu` | `ZHIPUAI_API_KEY` | `zhipu:glm-4` |
| DeepSeek | `deepseek` | `DEEPSEEK_API_KEY` | `deepseek:deepseek-chat` |
| 腾讯混元 | `hunyuan` | `TENCENTCLOUD_*` | `hunyuan:hunyuan-pro` |
| Ollama | `ollama` | 无需 | `ollama:llama3` |

### 7.2 配置示例

```python
# Python 代码配置
agent = Agent(
    llm="deepseek:deepseek-chat",
)

# YAML 配置
llm:
  provider: "qwen:qwen-plus"
  temperature: 0.1
  max_tokens: 4096
```

### 7.3 温度参数建议

| 场景 | temperature | 说明 |
|------|-------------|------|
| 故障诊断 | 0.1-0.3 | 精确、确定性回答 |
| 工单描述 | 0.3-0.5 | 结构化但自然 |
| 知识问答 | 0.5-0.7 | 平衡创造性和准确性 |

---

## 8. 自主预测性维护

ShuangAn 具备完整的**自主预测性维护**功能，可以24小时无人值守自动运行：

### 8.1 核心能力

| 能力 | 说明 |
|------|------|
| **自动监控** | 定时轮询传感器数据 |
| **自动预测** | 线性回归趋势分析，预测阈值 crossing 时间 |
| **自主决策** | 根据预测结果自动判断告警/工单/通知 |
| **自动执行** | 自动创建工单、发送通知消息 |

### 8.2 快速启动自主监控（5行代码）

```python
import asyncio
from shuangan.autonomous import AutonomousMonitor
from shuangan.connectors.iot import SimulatedSensorConnector
from shuangan.connectors.cmms import GenericCmmsConnector
from shuangan.connectors.comms import DingTalkConnector

# 初始化连接器
sensors = SimulatedSensorConnector(data_dir="./sample_data/sensor_logs")
cmms = GenericCmmsConnector(data_dir="./sample_data/cmms")
dingtalk = DingTalkConnector(app_key="...", app_secret="...")

# 创建并启动自主监控器
monitor = AutonomousMonitor(
    sensor_connector=sensors,
    cmms_connector=cmms,        # 自动创建工单
    comms_connector=dingtalk,   # 自动发消息
    check_interval_seconds=300, # 每5分钟检查
    asset_ids=["P-201", "COMP-301"],
)

async def main():
    await monitor.start()   # 开始自主运行
    await asyncio.sleep(86400)  # 运行24小时
    await monitor.stop()    # 停止

asyncio.run(main())
```

### 8.3 决策规则

| 场景 | 条件 | 自动动作 |
|------|------|---------|
| **CRITICAL** | 阈值将在24小时内超过 | 创建紧急工单 + 发送告警通知 |
| **WARNING** | 阈值将在72小时内超过 | 创建高优先级工单 + 通知 |
| **DEGRADING** | 阈值将在7天内超过 | 发送通知，建议纳入维护计划 |
| **MONITOR** | 趋势上升但无立即威胁 | 记录日志，加强监控频率 |
| **NORMAL** | 稳定或下降 | 无操作 |

### 8.4 自定义决策回调

```python
def on_decision(decision):
    """自定义决策处理逻辑。"""
    print(f"[决策] {decision.action} | {decision.asset_id} | {decision.severity}")
    print(f"  消息: {decision.message}")
    
    if decision.action == "work_order":
        wo = decision.details.get("work_order")
        print(f"  工单: {wo.id} (优先级: {wo.priority.value})")
        # 可以在这里集成企业微信、短信等
        send_enterprise_wechat(decision.message)

monitor = AutonomousMonitor(
    sensor_connector=sensors,
    on_decision=on_decision,
)
```

### 8.5 阈值配置

```python
monitor = AutonomousMonitor(
    sensor_connector=sensors,
    thresholds={
        "P-201": {
            "vibration_velocity_mm_s": 11.0,
            "bearing_temperature_de_c": 80.0,
        },
        "COMP-301": {
            "discharge_temperature_c": 120.0,
            "filter_differential_pressure_bar": 0.6,
        },
    },
)
```

### 8.6 自主监控架构

```
传感器数据 → 趋势预测(TrendPredictor) → 决策引擎(DecisionEngine) → 自动执行
                ↑                                    ↓
           异常检测(Z-score)                    告警/工单/通知
```

### 8.7 核心组件 API

#### TrendPredictor

```python
from shuangan.autonomous import TrendPredictor

predictor = TrendPredictor()

# 趋势预测
prediction = predictor.predict_trend(
    asset_id="P-201",
    parameter="vibration_velocity_mm_s",
    readings=readings,
    threshold=11.0,
)

# 结果属性
prediction.current_value      # 当前值
prediction.trend_direction    # increasing/decreasing/stable
prediction.trend_rate         # 变化率
prediction.predicted_value_24h  # 24小时预测
prediction.threshold_crossing_time  # 阈值 crossing 时间
prediction.confidence         # high/medium/low

# 异常检测
anomalies = predictor.detect_anomalies(
    asset_id="P-201",
    parameter="vibration_velocity_mm_s",
    readings=readings,
    z_threshold=2.5,
)
```

#### DecisionEngine

```python
from shuangan.autonomous import DecisionEngine

engine = DecisionEngine(
    alarm_threshold_hours=24,      # 告警阈值
    work_order_threshold_hours=72,  # 工单阈值
    notification_threshold_hours=168,  # 通知阈值
)

# 评估预测
decision = engine.evaluate_prediction(prediction)
# decision.action: "work_order" | "alarm" | "notify" | "none"
# decision.severity: "critical" | "warning" | "info"
# decision.message: 人类可读的消息
# decision.details: {work_order, alarm, hours_until_threshold}

# 评估异常
decision = engine.evaluate_anomaly(anomaly)
```

#### AutonomousMonitor

```python
from shuangan.autonomous import AutonomousMonitor

monitor = AutonomousMonitor(
    sensor_connector=sensors,
    cmms_connector=cmms,
    comms_connector=comms,
    check_interval_seconds=300,
    asset_ids=["P-201"],
    parameters=["vibration_velocity_mm_s"],
    thresholds={...},
    on_decision=callback,
)

await monitor.start()   # 启动
await monitor.stop()    # 停止
monitor.is_running      # 状态
monitor.get_status()    # 获取状态信息
```

---

## 9. 预测性维护实战

### 9.1 手动预测性维护流程

如需手动控制（非自主模式），可使用以下流程：

```python
import asyncio
from shuangan import Agent, Plant
from shuangan.connectors.cmms import GenericCmmsConnector
from shuangan.connectors.iot import SimulatedSensorConnector
from shuangan.connectors.docs import QdrantRAGForgeConnector
from shuangan.domain.services.failure_analyzer import FailureAnalyzer

async def predictive_maintenance():
    # 1. 初始化连接器
    cmms = GenericCmmsConnector(data_dir="./sample_data/cmms")
    sensors = SimulatedSensorConnector(data_dir="./sample_data/sensor_logs")
    docs = QdrantRAGForgeConnector(paths=["./sample_data/manuals"])
    
    await cmms.connect()
    await sensors.connect()
    await docs.connect()
    
    # 2. 加载故障模式
    failure_modes = await cmms.read_failure_modes()
    analyzer = FailureAnalyzer(failure_modes=failure_modes)
    
    # 3. 获取传感器数据
    trend = await sensors.get_related_readings("P-201")
    readings = trend["readings"]
    
    # 4. 趋势分析
    vibrations = [r["sensors"]["vibration_velocity_mm_s"] for r in readings]
    vib_change = vibrations[-1] - vibrations[0]
    
    if vib_change > 2.0:
        print(f"检测到退化趋势: 振动变化 +{vib_change:.1f} mm/s")
    
    # 5. 提取告警
    alarms = []
    for r in readings:
        if r.get("alarm"):
            alarms.append(r["alarm"])
    
    # 6. 故障诊断
    if alarms:
        from shuangan.domain.alarm import Alarm, Severity
        alarm_objs = [
            Alarm(
                id=a["id"],
                asset_id="P-201",
                severity=Severity(a["severity"].lower()),
                parameter=a["parameter"],
                value=a["value"],
                threshold=a["threshold"],
                unit="mm/s",
            )
            for a in alarms
        ]
        diagnosis = analyzer.diagnose(alarms=alarm_objs)
        print(f"诊断结果: {diagnosis[0].name if diagnosis else '无匹配'}")
    
    # 7. 检查备件
    parts = await cmms.read_spare_parts(asset_id="P-201")
    for p in parts:
        status = "充足" if p.stock_quantity > p.reorder_point else "不足"
        print(f"备件 {p.sku}: {p.stock_quantity}个 ({status})")
    
    # 8. 创建预测性工单
    from shuangan.domain.work_order import WorkOrder, WorkOrderType, Priority
    wo = WorkOrder(
        id="WO-PRED-001",
        type=WorkOrderType.PREDICTIVE,
        priority=Priority.HIGH,
        asset_id="P-201",
        description=f"预测性维护: 振动趋势异常 (+{vib_change:.1f} mm/s)",
    )
    await cmms.create_work_order(wo)
    
    # 断开连接
    await cmms.disconnect()
    await sensors.disconnect()
    await docs.disconnect()

asyncio.run(predictive_maintenance())
```

### 9.2 批量监控多个设备

```python
async def monitor_multiple_assets(asset_ids: list[str]):
    results = []
    for asset_id in asset_ids:
        trend = await sensors.get_related_readings(asset_id)
        # ... 分析逻辑
        results.append({"asset_id": asset_id, "status": status})
    
    # 按优先级排序
    priority_map = {"critical": 0, "warning": 1, "degrading": 2, "normal": 3}
    results.sort(key=lambda x: priority_map.get(x["status"], 4))
    return results
```

---

## 10. API 参考

### 10.1 Agent API

```python
class Agent:
    def __init__(
        self,
        name: str,
        plant: Plant,
        connectors: list,
        channels: list,
        llm: str = "ollama:llama3",
        workflows: list | None = None,
        sandbox: bool = False,
    )
    
    async def start(self) -> None
    async def stop(self) -> None
    def run(self) -> None  # 交互式CLI
    async def process_message(self, message: str) -> str
    
    @classmethod
    def from_config(cls, path: str) -> Agent
```

### 10.2 CMMS Connector API

```python
class GenericCmmsConnector:
    async def read_assets(self) -> list[Asset]
    async def read_work_orders(self, asset_id: str = "") -> list[WorkOrder]
    async def read_spare_parts(self, asset_id: str = "") -> list[SparePart]
    async def read_failure_modes(self) -> list[FailureMode]
    async def read_maintenance_history(self, asset_id: str) -> list[WorkOrder]
    async def get_asset(self, asset_id: str) -> Asset | None
    async def create_work_order(self, work_order: WorkOrder) -> WorkOrder
    async def health_check(self) -> ConnectorHealth
```

### 10.3 Sensor Connector API

```python
class SimulatedSensorConnector:
    async def get_latest_reading(self, asset_id: str) -> dict
    async def get_related_readings(self, asset_id: str) -> dict

class MqttConnector:
    async def subscribe(self, callback) -> Subscription
    async def publish(self, topic: str, message: str, qos: int = 0) -> None
```

### 10.4 FailureAnalyzer API

```python
class FailureAnalyzer:
    def __init__(self, failure_modes: list[FailureMode] | None = None)
    def register_failure_mode(self, fm: FailureMode) -> None
    def diagnose(self, alarms: list[Alarm] | None = None, **kwargs) -> list
```

### 10.5 MaintenanceScheduler API

```python
class MaintenanceScheduler:
    def next_due_date(self, plan: MaintenancePlan, last_executed: date) -> date
    def is_overdue(self, plan: MaintenancePlan, last_executed: date) -> bool
    def find_window(self, asset_id: str = "") -> dict
    def scan_due_plans(self, horizon_days: int = 14) -> list[dict]
```

### 10.6 AutonomousMonitor API

```python
class AutonomousMonitor:
    def __init__(
        self,
        sensor_connector: BaseConnector,
        cmms_connector: BaseConnector | None = None,
        comms_connector: BaseConnector | None = None,
        check_interval_seconds: float = 300.0,
        asset_ids: list[str] | None = None,
        parameters: list[str] | None = None,
        thresholds: dict[str, dict[str, float]] | None = None,
        on_decision: Callable[[Decision], Any] | None = None,
    )
    
    async def start(self) -> None
    async def stop(self) -> None
    @property
    def is_running(self) -> bool
    def get_status(self) -> dict
```

### 10.7 TrendPredictor API

```python
class TrendPredictor:
    def predict_trend(
        self,
        *,
        asset_id: str,
        parameter: str,
        readings: list[dict],
        threshold: float | None = None,
        unit: str = "",
    ) -> TrendPrediction | None
    
    def detect_anomalies(
        self,
        *,
        asset_id: str,
        parameter: str,
        readings: list[dict],
        z_threshold: float = 2.5,
    ) -> list[AnomalyDetection]
    
    def store_reading(self, asset_id: str, parameter: str, timestamp: datetime, value: float) -> None
    def get_history(self, asset_id: str, parameter: str, limit: int = 100) -> list[dict]
```

### 10.8 DecisionEngine API

```python
class DecisionEngine:
    def __init__(
        self,
        *,
        alarm_threshold_hours: float = 24.0,
        work_order_threshold_hours: float = 72.0,
        notification_threshold_hours: float = 168.0,
    )
    
    def evaluate_prediction(self, prediction: Any, current_alarms: list[Alarm] | None = None) -> Decision
    def evaluate_anomaly(self, anomaly: Any) -> Decision
    def get_decision_history(self, asset_id: str = "", limit: int = 50) -> list[Decision]
    def record_decision(self, decision: Decision) -> None
```

---

## 11. 故障排查

### 11.1 常见问题

| 问题 | 原因 | 解决方案 |
|------|------|---------|
| `ModuleNotFoundError` | 未安装依赖 | `pip install -e ".[all]"` |
| `SyntaxError: invalid non-printable character` | UTF-8 BOM | 已修复，重新拉取代码 |
| LLM 返回空 | API Key 错误 | 检查环境变量 |
| 连接器连接失败 | 路径错误 | 检查 `data_dir` 路径 |
| 中文乱码 | 编码问题 | 确保文件为 UTF-8 |
| 自主监控不触发决策 | 数据正常无趋势 | 检查模拟数据是否有上升趋势 |
| 阈值 crossing 为负数 | 历史数据已超阈值 | 使用当前时间作为基准计算 |

### 11.2 调试模式

```python
from shuangan.observability.logging import configure_logging
configure_logging(level="DEBUG")
```

### 11.3 测试验证

```bash
# 运行全部单元测试
pytest tests/unit -q

# 运行集成测试（需配置对应环境）
pytest tests/integration -q

# 运行特定模块测试
pytest tests/unit/domain/test_work_order.py -q
pytest tests/unit/test_entity_resolver.py -q

# 运行测试并查看覆盖率
pytest tests/unit --cov=shuangan --cov-report=term-missing -q

# 验证文档中的代码片段
pytest tests/validate_doc_snippets.py -q
```

### 11.4 获取帮助

```python
# 查看 Agent 可用工具
print(agent._get_available_tools())

# 查看连接器健康状态
health = await connector.health_check()
print(health.status, health.message)

# 查看自主监控状态
status = monitor.get_status()
print(status)
```

---

## 附录

### A. 模拟数据文件结构

```
examples/sample_data/
├── cmms/
│   ├── assets.json          # 6台设备
│   ├── work_orders.json     # 5个工单
│   ├── spare_parts.json     # 6种备件
│   ├── failure_modes.json   # 10种故障模式
│   └── maintenance_plans.json
├── sensor_logs/
│   ├── pump_p201_readings.json       # P-201泵轴承磨损数据
│   └── compressor_comp301_readings.json  # COMP-301过滤器堵塞数据
└── manuals/
    ├── pump_p201_manual.md           # P-201泵维修手册
    └── compressor_comp301_manual.md  # COMP-301压缩机维修手册
```

### B. 环境变量完整列表

```bash
# LLM API Keys
export OPENAI_API_KEY="sk-..."
export DASHSCOPE_API_KEY="sk-..."
export DEEPSEEK_API_KEY="sk-..."
export ZHIPUAI_API_KEY="..."
export QIANFAN_ACCESS_KEY="..."
export QIANFAN_SECRET_KEY="..."
export TENCENTCLOUD_SECRET_ID="..."
export TENCENTCLOUD_SECRET_KEY="..."

# 通信平台
export DINGTALK_APP_KEY="..."
export DINGTALK_APP_SECRET="..."
export FEISHU_APP_ID="..."
export FEISHU_APP_SECRET="..."
export WECHAT_CORP_ID="..."
export WECHAT_CORP_SECRET="..."

# 数据库
export QDRANT_URL="http://localhost:6333"
```

### C. 相关文档索引

| 文档 | 路径 |
|------|------|
| 架构设计 | [docs/architecture.md](docs/architecture.md) |
| 领域模型 | [docs/domain.md](docs/domain.md) |
| 快速开始 | [docs/quickstart.md](docs/quickstart.md) |
| YAML配置 | [docs/yaml-config.md](docs/yaml-config.md) |
| 连接器开发 | [docs/connectors/custom.md](docs/connectors/custom.md) |
| MCP Server | [docs/mcp-server.md](docs/mcp-server.md) |
| 部署指南 | [docs/deployment/docker.md](docs/deployment/docker.md) |
| RAGForge集成 | [RAGFORGE_README.md](RAGFORGE_README.md) |
| 变更日志 | [CHANGELOG.md](CHANGELOG.md) |
| 贡献指南 | [CONTRIBUTING.md](CONTRIBUTING.md) |



## 12. Web 控制台（ShuangAn Console）使用指南

双安框架自带可视化 Web 控制台（web/ 目录，FastAPI 后端 + React 前端），开发者与运维/设备人员均可直接使用。

### 12.1 启动与登录
- 本地开发：见 web/README.md（后端 8000 / 前端 5173）。
- 生产部署：见 web/deploy/README.md（Docker Compose 全栈，含 HTTPS 说明）。
- 首次使用：注册组织（注册者自动成为 owner），随后登录即可。

### 12.2 界面导航
顶部按角色展示入口：
- 所有成员：对话（提问/确认写操作）、看板（设备/工单/备件/预警）。
- owner / admin 额外有「组织管理」后台，内含四个页签：
  1. 成员：查看成员列表、调整角色（角色显示为 管理员/成员/只读；创建者为「管理员（创建者）」）、重置成员密码（生成一次性链接）、移出成员；可开启「允许自助注册」让新用户注册时直接加入本组织（普通后台体验）；邀请成员（生成带 token 的一次性链接）作为关闭自助注册时的补充。
  2. 连接器：配置资产连接器（如通用 REST CMMS，url/api_key 或本地 data_dir），可测试连接；密钥加密存储、界面不显示明文。
  3. 模型：配置对话 Agent 使用的大模型——本地 Ollama，或线上 OpenAI 兼容接口（Base URL + API Key + 模型名，含 DeepSeek 官方等快捷端点），可测试连通。
  4. 监控：组织用量、会话审计、成本估算；平台运维账号另可见「平台监控」（系统健康 + 全租户列表）。

### 12.3 角色权限速查
- owner：可管理全部成员与角色（含其他 owner/管理员）、配置模型与连接器、查看组织监控。
- admin：可管理 member/viewer 的成员与角色、配置模型与连接器、查看组织监控。
- member：创建会话并发消息（可确认写操作）。
- viewer：只读（可看会话历史、看板）。

### 12.4 常见问题
- 忘记密码：登录页点「忘记密码」输入邮箱（需配置 SMTP 才会真正发邮件）；未配 SMTP 时请组织管理员在「组织管理 → 成员」点成员行的「重置密码」，把生成的一次性链接发给本人即可。
- 如何让别人自己注册进来：在「组织管理 → 成员」开启「允许自助注册」，注册页即出现本组织选项，新用户注册后成为普通成员。
- 对话提示尚未接入 LLM：先在「组织管理 → 模型」配置并启用模型（本地 Ollama / 线上 OpenAI 兼容均可）；开发环境也可设置 SHUANG_CONSOLE_DEFAULT_LLM（如 ollama:llama3:8b 或 deepseek:deepseek-chat）作为全局默认。
- 使用线上第三方模型（如 DeepSeek）需要在「模型」页填 Base URL、API Key 与模型名并点击测试连接确认，提示连通后再保存启用。
- 该组织已配置资产连接器：一个组织仅支持一个 CMMS，先停用或删除再新建。
- 写操作未执行：处于两轮确认状态，仅发起者发送是/确认才执行；其它内容会取消该待确认操作。

更多接口细节见 web/README.md。
