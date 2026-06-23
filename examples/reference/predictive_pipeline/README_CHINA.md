# 双安 - 国内预测性维护完整示例

## 📋 目录

- [概述](#概述)
- [完整功能](#完整功能)
- [快速开始](#快速开始)
- [MQTT 真实传感器接入](#mqtt-真实传感器接入)
- [OPC UA 真实传感器接入](#opc-ua-真实传感器接入)
- [国内通信平台通知](#国内通信平台通知)
- [架构说明](#架构说明)

## 概述

这个示例展示了**完整的预测性维护流程**，从实时传感器数据接入到自动工单生成。

### 支持的传感器协议

- **MQTT** - 工业物联网标准协议
- **OPC UA** - 工业自动化标准协议
- **模拟数据** - 用于演示和测试

### 支持的国内通信平台

- 企业微信
- 钉钉
- 飞书

## 完整功能

### 10 步完整流程

1. **传感器告警检测** - MQTT/OPC UA 实时数据接入，阈值触发告警
2. **相关传感器读取** - 读取关联的多个传感器数据
3. **规则诊断** - 基于故障模式分类进行初步判断
4. **RAG 检索手册** - 在设备维护手册中搜索相关内容
5. **LLM 诊断综合** - 综合分析，给出根本原因和风险评估
6. **备件库存检查** - 检查所需备件的可用性
7. **历史维护记录** - 查看该设备的历史工单
8. **预测性工单生成** - 自动生成预测性类型的维护工单
9. **维护窗口查找** - 查找最佳维护时机
10. **调度优化** - 优化维护计划，评估生产影响

## 快速开始

### 方式 1: 模拟数据（最简单，推荐）

```bash
# 进入目录
cd examples/reference/predictive_pipeline

# 运行国内版示例（使用 Ollama 本地免费模型）
python agent_china.py --llm ollama:llama3 --sandbox
```

### 方式 2: 使用国内大模型

```bash
# 通义千问（阿里云）
$env:DASHSCOPE_API_KEY="your_api_key"
python agent_china.py --llm qwen:qwen-plus --sandbox

# DeepSeek
$env:DEEPSEEK_API_KEY="your_api_key"
python agent_china.py --llm deepseek:deepseek-chat --sandbox
```

### 方式 3: 完整 Qdrant + RAGForge 版本

```bash
# 进入目录
cd examples/quickstart

# 运行国内版（带 Qdrant 向量检索）
python agent_cn.py --llm ollama:llama3 --qdrant
```

## MQTT 真实传感器接入

### MQTT 配置示例

```python
from shuangan.connectors.iot import MqttConnector

mqtt = MqttConnector(
    broker="localhost",
    port=1883,
    username="your_username",  # 可选
    password="your_password",  # 可选
    tls=False,  # 生产环境请开启
    topics=[
        {
            "topic": "plant/sensors/pump-201/vibration",
            "asset_id": "P-201",
            "parameter": "vibration_velocity",
            "threshold": 6.0,
            "unit": "mm/s",
            "severity": "HIGH",
            "payload_format": "json",
            "value_path": "data.value"
        },
        {
            "topic": "plant/sensors/pump-201/temperature",
            "asset_id": "P-201",
            "parameter": "bearing_temperature",
            "threshold": 80.0,
            "unit": "°C",
            "severity": "WARNING",
            "payload_format": "json",
            "value_path": "data.value"
        },
        {
            "topic": "plant/sensors/#",  # 通配符，监听所有传感器
            "asset_id": "wildcard",
            "parameter": "generic",
            "threshold": 0.0,  # 0 表示总是处理
            "unit": "",
            "severity": "INFO"
        }
    ]
)

await mqtt.connect()
```

### MQTT 消息格式

#### JSON 格式（推荐）

```json
{
  "data": {
    "value": 6.8,
    "unit": "mm/s",
    "timestamp": "2024-06-02T10:30:00Z"
  },
  "metadata": {
    "sensor_type": "vibration",
    "location": "生产车间 A"
  }
}
```

#### 原始格式

```plaintext
6.8
```

#### Sparkplug B 格式

```json
{
  "metrics": [
    {
      "name": "vibration_velocity",
      "value": 6.8,
      "timestamp": 1717324200000
    }
  ]
}
```

### 运行带 MQTT 的示例

```bash
# 安装 MQTT 依赖
pip install shuangan-ai[mqtt]

# 运行国内版示例（带 MQTT 真实传感器数据）
python agent_china.py --llm ollama:llama3 --mqtt --sandbox
```

## OPC UA 真实传感器接入

### OPC UA 配置示例

```python
from shuangan.connectors.iot import OpcUaConnector

opcua = OpcUaConnector(
    endpoint="opc.tcp://plc-line1:4840",
    security_mode="SignAndEncrypt",  # "None", "Sign", "SignAndEncrypt"
    security_policy="Basic256Sha256",
    certificate="/path/to/client_cert.pem",  # 可选
    private_key="/path/to/client_key.pem",  # 可选
    username="your_username",  # 可选
    password="your_password",  # 可选
    subscriptions=[
        {
            "node_id": "ns=2;s=Pump.P201.Vibration",
            "sampling_interval_ms": 1000,
            "asset_id": "P-201",
            "parameter": "vibration_velocity",
            "threshold": 6.0,
            "unit": "mm/s",
            "severity": "HIGH"
        },
        {
            "node_id": "ns=2;s=Pump.P201.Temperature",
            "sampling_interval_ms": 1000,
            "asset_id": "P-201",
            "parameter": "bearing_temperature",
            "threshold": 80.0,
            "unit": "°C",
            "severity": "WARNING"
        }
    ]
)

await opcua.connect()
```

### 运行带 OPC UA 的示例

```bash
# 安装 OPC UA 依赖
pip install shuangan-ai[opcua]

# 运行国内版示例（带 OPC UA 真实传感器数据）
python agent_china.py --llm ollama:llama3 --opcua --sandbox
```

## 国内通信平台通知

### 钉钉通知

```python
from shuangan.connectors.comms import DingTalkConnector

dingtalk = DingTalkConnector(
    app_key="your_app_key",
    app_secret="your_app_secret"
)

# 发送通知
await dingtalk.send_message(
    chat_id="your_chat_id",
    text="⚠️ 告警：P-201 泵振动值 6.8 mm/s，超过阈值 6.0 mm/s"
)
```

### 飞书通知

```python
from shuangan.connectors.comms import FeishuConnector

feishu = FeishuConnector(
    app_id="your_app_id",
    app_secret="your_app_secret"
)

await feishu.send_message(
    chat_id="your_chat_id",
    text="⚠️ 告警：P-201 泵振动值 6.8 mm/s，超过阈值"
)
```

### 企业微信通知

```python
from shuangan.connectors.comms import WeChatConnector

wechat = WeChatConnector(
    corpid="your_corp_id",
    corpsecret="your_corp_secret",
    agentid="your_agent_id"
)

await wechat.send_message(
    chat_id="your_chat_id",
    text="⚠️ 告警：P-201 泵振动值 6.8 mm/s"
)
```

### 运行带通信平台的示例

```bash
# 运行示例（带钉钉通知）
python agent_china.py --llm ollama:llama3 --comm dingtalk --sandbox

# 运行示例（带飞书通知）
python agent_china.py --llm ollama:llama3 --comm feishu --sandbox

# 运行示例（带企业微信通知）
python agent_china.py --llm ollama:llama3 --comm wechat --sandbox
```

## 架构说明

### 数据流向图

```
┌─────────────────────────────────────────────────────────────────┐
│                    工业传感器网络                                 │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐            │
│  │传感器 P-201│ │传感器 P-202│ │传感器 C-301│ │传感器 ...│            │
│  └──────────┘ └──────────┘ └──────────┘ └──────────┘            │
└─────────────────────────────────────────────────────────────────┘
                              │
                              │ MQTT/OPC UA
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                  IoT 连接器层                                     │
│ ┌─────────────────────┐  ┌─────────────────────┐                │
│ │   MqttConnector     │  │   OpcUaConnector    │                │
│ │  - 订阅主题         │  │  - 订阅节点        │
│ │  - 阈值告警检测     │  │  - 阈值告警检测     │
│ └─────────────────────┘  └─────────────────────┘                │
└─────────────────────────────────────────────────────────────────┘
                              │
                              │ 告警事件
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                  Agent 核心调度层                                │
│  ┌───────────────────────────────────────────────────────────┐ │
│  │  10 步预测性维护工作流                                       │
│  │  ┌─────────────────────────────────────────────────────────┐ │
│  │  │  1. enrich_alarm    (丰富告警数据)                       │ │
│  │  │  2. diagnose_rules  (规则诊断)                           │ │
│  │  │  3. search_manuals  (RAG 搜索手册)                       │ │
│  │  │  4. diagnose_llm    (LLM 综合诊断)                       │ │
│  │  │  5. check_parts     (备件检查)                           │ │
│  │  │  6. check_history   (历史记录)                           │ │
│  │  │  7. draft_wo        (工单草稿)                           │ │
│  │  │  8. submit_wo      (提交工单)                           │ │
│  │  │  9. find_window    (维护窗口)                           │ │
│  │  │ 10. optimize_schedule (调度优化)                         │ │
│  │  └─────────────────────────────────────────────────────────┘ │
│  └───────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────┘
                              │
                              │ 通知与工单
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                  输出层                                           │
│ ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐            │
│ │ CMMS 工单│ │ 钉钉通知 │ │ 飞书通知 │ │微信通知 │            │
│ └──────────┘ └──────────┘ └──────────┘ └──────────┘            │
└─────────────────────────────────────────────────────────────────┘
```

### 告警配置

#### 阈值定义

| 参数 | 说明 | 单位 | 默认值 |
|-----|-----|------|-------|
| threshold | 告警阈值 | - | 0.0（禁用）|
| severity | 严重级别 | - | WARNING |
| sampling_interval | 采样间隔 | ms | 1000 |

#### 告警级别

| 级别 | 颜色 | 含义 |
|-----|-----|------|
| INFO | 蓝 | 信息通知 |
| WARNING | 黄 | 警告 |
| HIGH | 橙 | 高风险 |
| CRITICAL | 红 | 严重风险 |

## 完整命令行选项

```bash
# 查看帮助
python agent_china.py --help

# 所有选项
python agent_china.py
  --llm ollama:llama3          # LLM 模型：ollama:llama3、qwen:qwen-plus
  --verbose                    # 详细输出
  --mqtt                      # 使用 MQTT 真实传感器
  --opcua                     # 使用 OPC UA 真实传感器
  --comm dingtalk|feishu|wechat # 通信平台：钉钉、飞书、企业微信
  --sandbox                   # 沙箱模式（安全测试）
  --live                      # 生产模式（真实操作）
```

## 生产环境部署建议

### 1. 使用 Qdrant 向量存储

```bash
# 安装依赖
pip install qdrant-client fastembed

# 使用 Qdrant 本地持久化
python agent_china.py --llm ollama:llama3 --sandbox
```

### 2. 使用 Docker 部署

```bash
# 创建配置文件
cat > config.yaml << EOF
name: "双安生产实例"
llm: "qwen:qwen-plus"
connectors:
  cmms:
    type: generic
    data_dir: "./data/cmms"
  docs:
    type: qdrant_ragforge
    paths: ["./data/manuals"]
  iot:
    type: mqtt
    broker: "mqtt-broker.local"
    topics: [...]
  comm:
    type: dingtalk
    app_key: "..."
    app_secret: "..."
EOF

# 使用 Docker（参考 deploy 目录）
docker-compose up
```

## 常见问题

### Q: 如何处理多个传感器？

A: 配置多个 MQTT 主题或 OPC UA 节点，每个对应一个 asset_id。

### Q: 告警阈值可以动态调整吗？

A: 可以。工作流中可以调用工具更新阈值。

### Q: 如何处理网络中断？

A: 连接器有自动重连机制，MQTT 有缓存机制。

---

**双安 - 让工业设备维护更智能**
