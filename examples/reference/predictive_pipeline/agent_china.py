#!/usr/bin/env python3
"""
双安 - 国内预测性维护完整示例

包含：
- 真实 MQTT/OPC UA 传感器数据接入（可选）
- 自动告警检测与诊断
- RAG 增强检索设备手册
- 预测性工单自动生成
- 国内通信平台通知（企业微信、钉钉、飞书）
"""

from __future__ import annotations

import argparse
import sys
import asyncio
from pathlib import Path

_repo_root = Path(__file__).resolve().parent.parent.parent.parent
_examples_dir = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_repo_root / "src"))
sys.path.insert(0, str(_examples_dir))

from _mode import add_mode_flags, resolve_sandbox
from _preflight import check

from shuangan import Agent, Plant
from shuangan.connectors.cmms import GenericCmmsConnector
from shuangan.connectors.comms.telegram import CliChannel
from shuangan.connectors.docs import QdrantRAGForgeConnector
from shuangan.workflows import Step, Workflow

SAMPLE_DIR = _examples_dir / "sample_data"


# ── 10 步预测性维护工作流定义 ──────────────────────────────────────────

predictive_maintenance_china = Workflow(
    name="双安 - 预测性维护完整流程",
    description="传感器告警 → 诊断 → 预测性工单 → 国内平台通知",
    trigger="alarm",
    steps=[
        # 阶段 1: 检测
        Step(
            "enrich_alarm",
            action="sensors.get_related_readings",
            description="读取告警设备的相关传感器值",
        ),
        # 阶段 2: 诊断（规则 + LLM）
        Step(
            "diagnose_rules",
            action="failure_analyzer.diagnose",
            description="基于故障模式分类规则诊断",
        ),
        Step(
            "search_manuals",
            action="docs.search_documents",
            description="RAG 搜索设备手册",
        ),
        Step(
            "diagnose_llm",
            action="agent.reason",
            prompt=(
                "你是专业的设备故障诊断专家。\n"
                "告警数据：{enrich_alarm}\n"
                "规则诊断结果：{diagnose_rules}\n"
                "手册内容：{search_manuals}\n\n"
                "请提供：根本原因、置信度、24 小时风险评估。"
            ),
        ),
        # 阶段 3: 行动
        Step(
            "check_parts",
            action="cmms.read_spare_parts",
            description="检查备件库存可用性",
        ),
        Step(
            "check_history",
            action="cmms.read_maintenance_history",
            description="查看历史维护记录",
        ),
        Step(
            "draft_wo",
            action="agent.reason",
            prompt=(
                "你是工单专家。根据以下信息：\n"
                "诊断结果：{diagnose_llm}\n"
                "备件信息：{check_parts}\n"
                "历史记录：{check_history}\n\n"
                "请创建：优先级、描述、所需技能、安全注意事项。"
            ),
        ),
        Step(
            "submit_wo",
            action="work_order_factory.create",
            description="在 CMMS 中创建工单",
        ),
        # 阶段 4: 优化
        Step(
            "find_window",
            action="maintenance_scheduler.find_window",
            description="查找可用维护窗口",
        ),
        Step(
            "optimize_schedule",
            action="agent.reason",
            prompt=(
                "你是计划优化专家。根据：\n"
                "工单：{submit_wo}\n"
                "可用窗口：{find_window}\n\n"
                "推荐：最佳时间、分组机会、生产影响评估。"
            ),
        ),
    ],
)


def build_agent(llm: str = "ollama:llama3", sandbox: bool = True,
                use_mqtt: bool = False, use_opcua: bool = False,
                comm_platform: str = "") -> Agent:
    """构建完整的预测性维护代理（国内版）"""
    cmms = GenericCmmsConnector(data_dir=SAMPLE_DIR / "cmms")
    docs = QdrantRAGForgeConnector(paths=[SAMPLE_DIR / "manuals"])

    # 选择传感器连接器
    connectors = [cmms, docs]

    if use_mqtt:
        # 真实 MQTT 传感器数据接入（生产环境）
        from shuangan.connectors.iot import MqttConnector
        sensors = MqttConnector(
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
                    "value_path": "data.value"
                },
                {
                    "topic": "plant/sensors/pump-201/temperature",
                    "asset_id": "P-201",
                    "parameter": "bearing_temperature",
                    "threshold": 80.0,
                    "unit": "°C",
                    "payload_format": "json",
                    "value_path": "data.value"
                }
            ]
        )
        connectors.append(sensors)
    elif use_opcua:
        # 真实 OPC UA 传感器数据接入（生产环境）
        from shuangan.connectors.iot import OpcUaConnector
        sensors = OpcUaConnector(
            endpoint="opc.tcp://plc-line1:4840",
            security_mode="None",
            subscriptions=[
                {
                    "node_id": "ns=2;s=Pump.P201.Vibration",
                    "sampling_interval_ms": 1000,
                    "asset_id": "P-201",
                    "parameter": "vibration_velocity",
                    "threshold": 6.0,
                    "unit": "mm/s"
                },
                {
                    "node_id": "ns=2;s=Pump.P201.Temperature",
                    "sampling_interval_ms": 1000,
                    "asset_id": "P-201",
                    "parameter": "bearing_temperature",
                    "threshold": 80.0,
                    "unit": "°C"
                }
            ]
        )
        connectors.append(sensors)
    else:
        # 模拟传感器数据（演示用）
        from shuangan.connectors.iot import SimulatedSensorConnector
        sensors = SimulatedSensorConnector(data_dir=SAMPLE_DIR / "sensor_logs")
        connectors.append(sensors)

    # 选择通信平台
    channels = [CliChannel()]
    if comm_platform == "dingtalk":
        from shuangan.connectors.comms import DingTalkConnector
        dingtalk = DingTalkConnector(
            app_key="your_app_key",
            app_secret="your_app_secret"
        )
        connectors.append(dingtalk)
    elif comm_platform == "feishu":
        from shuangan.connectors.comms import FeishuConnector
        feishu = FeishuConnector(
            app_id="your_app_id",
            app_secret="your_app_secret"
        )
        connectors.append(feishu)
    elif comm_platform == "wechat":
        from shuangan.connectors.comms import WeChatConnector
        wechat = WeChatConnector(
            corpid="your_corp_id",
            corpsecret="your_corp_secret",
            agentid="your_agent_id"
        )
        connectors.append(wechat)

    return Agent(
        name="双安 - 预测性维护助手",
        plant=Plant(name="国内示例工厂"),
        connectors=connectors,
        channels=channels,
        llm=llm,
        workflows=[predictive_maintenance_china],
        sandbox=sandbox,
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="双安 - 国内预测性维护完整示例"
    )
    parser.add_argument(
        "--llm", default="ollama:llama3",
        help="LLM 提供商：openai:gpt-4o、qwen:qwen-plus、deepseek:deepseek-chat"
    )
    parser.add_argument(
        "--verbose", action="store_true", help="详细输出"
    )
    parser.add_argument(
        "--mqtt", action="store_true", help="使用 MQTT 真实传感器数据"
    )
    parser.add_argument(
        "--opcua", action="store_true", help="使用 OPC UA 真实传感器数据"
    )
    parser.add_argument(
        "--comm", default="",
        choices=["dingtalk", "feishu", "wechat"],
        help="通信平台：钉钉、飞书、企业微信"
    )

    add_mode_flags(parser, default_sandbox=True)
    args = parser.parse_args()

    check(llm=args.llm)

    if args.verbose:
        from shuangan.observability.logging import configure_logging
        configure_logging(level="DEBUG")

    sandbox = resolve_sandbox(args, default=True)

    agent = build_agent(
        llm=args.llm,
        sandbox=sandbox,
        use_mqtt=args.mqtt,
        use_opcua=args.opcua,
        comm_platform=args.comm
    )

    mode = "沙箱模式" if sandbox else "生产模式"
    print("\n" + "=" * 60)
    print("双安 - 国内预测性维护完整示例")
    print("=" * 60)
    print(f"  LLM 模型：{args.llm}")
    print(f"  运行模式：{mode}")
    if args.mqtt:
        print(f"  传感器：MQTT 真实数据")
    elif args.opcua:
        print(f"  传感器：OPC UA 真实数据")
    else:
        print(f"  传感器：模拟数据（演示用）")
    if args.comm:
        print(f"  通信平台：{args.comm}")
    print("=" * 60)
    print(f"  工作流：{len(predictive_maintenance_china.steps)} 步（3 LLM + 7 确定性）")
    print("  流程：传感器告警 → 诊断 → 工单 → 通知 → 调度")
    print("=" * 60 + "\n")

    agent.run()


if __name__ == "__main__":
    main()
