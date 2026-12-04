"""Connector catalog, construction and test-connection helpers (P3).

The console stores *declarations* (JSON settings with encrypted secrets) and
rehydrates real framework connector instances only when needed:

* :func:`build_connector` — one instance from a type + decrypted settings;
* :func:`test_connector` — construct + ``connect()`` (the framework REST
  connectors validate the endpoint during connect);
* :func:`load_agent_specs` — the enabled *asset-capable* connectors of an org,
  which are the ones the chat Agent consumes (one per org, enforced by the API).

``CONNECTOR_TYPES`` mirrors the framework's registry so the UI offers exactly
what the framework can instantiate.
"""

from __future__ import annotations

import asyncio
import importlib
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import ConnectorConfig
from app.services.crypto import decrypt_settings
from shuangan.agent.tool_errors import public_error_text

logger = structlog.get_logger(__name__)


class CatalogEntry:
    """Static description of one connectable type."""

    __slots__ = ("connector_type", "label", "description", "kind", "asset_capable")

    def __init__(
        self,
        connector_type: str,
        label: str,
        description: str,
        kind: str,
        asset_capable: bool,
    ) -> None:
        self.connector_type = connector_type
        self.label = label
        self.description = description
        self.kind = kind
        self.asset_capable = asset_capable


# type key -> (import path of class). Mirrors shuangan.runtime + extras.
_IMPORT_PATHS: dict[str, str] = {
    "generic_cmms": "shuangan.connectors.cmms.generic.GenericCmmsConnector",
    "sap_pm": "shuangan.connectors.cmms.sap_pm.SapPmConnector",
    "maximo": "shuangan.connectors.cmms.maximo.MaximoConnector",
    "upkeep": "shuangan.connectors.cmms.upkeep.UpKeepConnector",
    "excel_csv": "shuangan.connectors.docs.excel.ExcelCsvConnector",
    "sql": "shuangan.connectors.sql.generic.GenericSqlConnector",
    "opcua": "shuangan.connectors.iot.opcua.OpcUaConnector",
    "mqtt": "shuangan.connectors.iot.mqtt.MqttConnector",
    "document_store": "shuangan.connectors.docs.document_store.DocumentStoreConnector",
    "telegram": "shuangan.connectors.comms.telegram.TelegramConnector",
    "slack": "shuangan.connectors.comms.slack.SlackConnector",
    "email": "shuangan.connectors.comms.email.EmailConnector",
    "calendar": "shuangan.connectors.calendar.connector.CalendarConnector",
    "dingtalk": "shuangan.connectors.comms.dingtalk.DingTalkConnector",
    "feishu": "shuangan.connectors.comms.feishu.FeishuConnector",
    "wechat": "shuangan.connectors.comms.wechat.WeChatConnector",
}

CONNECTOR_TYPES: list[CatalogEntry] = [
    CatalogEntry("generic_cmms", "通用 REST CMMS", "任意 REST CMMS（url + api_key 或本地 data_dir）", "cmms", True),
    CatalogEntry("sap_pm", "SAP PM (S/4HANA)", "SAP PM OData 设备/工单/备件（BOM）", "cmms", True),
    CatalogEntry("maximo", "IBM Maximo", "Maximo OSLC/JSON", "cmms", True),
    CatalogEntry("upkeep", "UpKeep", "UpKeep REST v2", "cmms", True),
    CatalogEntry("excel_csv", "Excel / CSV 文件", "本地文件数据源（data_dir + schema 映射）", "cmms", True),
    CatalogEntry("sql", "SQL 数据库", "PostgreSQL/SQL Server/SQLite/DB2 只读查询", "cmms", True),
    CatalogEntry("mqtt", "MQTT 传感器", "MQTT 订阅（Sparkplug B 等）", "iot", False),
    CatalogEntry("opcua", "OPC UA 传感器", "OPC UA 客户端订阅监控", "iot", False),
    CatalogEntry("document_store", "文档知识库", "标准文档 RAG（ChromaDB + LangChain）", "docs", False),
    CatalogEntry("telegram", "Telegram", "Telegram Bot 通道", "comms", False),
    CatalogEntry("slack", "Slack", "Slack Socket Mode 通道", "comms", False),
    CatalogEntry("dingtalk", "钉钉", "钉钉机器人通道", "comms", False),
    CatalogEntry("feishu", "飞书", "飞书机器人通道", "comms", False),
    CatalogEntry("wechat", "企业微信", "企业微信应用通道", "comms", False),
    CatalogEntry("email", "邮件", "SMTP/IMAP / Gmail API 通道", "comms", False),
    CatalogEntry("calendar", "日历 / 排班", "Google / Outlook / iCal 日历", "comms", False),
]

CATALOG_BY_TYPE = {e.connector_type: e for e in CONNECTOR_TYPES}


def is_known_type(connector_type: str) -> bool:
    return connector_type in CATALOG_BY_TYPE


def is_asset_capable(connector_type: str) -> bool:
    entry = CATALOG_BY_TYPE.get(connector_type)
    return bool(entry and entry.asset_capable)


def _import_class(dotted_path: str) -> type:
    module_path, class_name = dotted_path.rsplit(".", 1)
    module = importlib.import_module(module_path)
    return getattr(module, class_name)


def _coerce_generic_cmms_settings(settings: dict[str, Any]) -> dict[str, Any]:
    """Flatten the common bearer-token auth shortcut for the REST mode.

    The framework's YAML loader pre-coerces an ``auth`` block into a typed
    auth object; the console receives plain JSON, so map the ubiquitous
    ``{type: bearer, token}`` block onto the connector's ``api_key``
    shortcut. Anything else passes through untouched and may fail at
    connect time with a descriptive error.
    """
    auth = settings.get("auth")
    if isinstance(auth, dict) and not settings.get("api_key"):
        if auth.get("type") in (None, "bearer") and auth.get("token"):
            settings = dict(settings)
            settings.pop("auth", None)
            settings["api_key"] = auth["token"]
    return settings


def build_connector(connector_type: str, settings: dict[str, Any]) -> Any:
    """Instantiate a framework connector from decrypted settings.

    Raises:
        ValueError: with a human-readable cause (unknown type, missing
            optional dependency, wrong kwargs, missing requirement).
    """
    path = _IMPORT_PATHS.get(connector_type)
    if path is None:
        raise ValueError(f"不支持的连接器类型：{connector_type}")
    try:
        cls = _import_class(path)
    except ImportError as exc:  # optional dependency of the framework
        raise ValueError(f"连接器 {connector_type} 的依赖未安装：{exc}") from exc

    prepared = _coerce_generic_cmms_settings(settings) if connector_type == "generic_cmms" else settings
    try:
        return cls(**prepared)
    except TypeError as exc:
        raise ValueError(f"连接器 {connector_type} 配置字段不正确：{exc}") from exc
    except ValueError as exc:
        raise ValueError(f"连接器 {connector_type} 配置不合法：{exc}") from exc


async def test_connector(connector_type: str, settings: dict[str, Any]) -> dict[str, Any]:
    """Construct a connector from decrypted settings and probe its connection.

    Returns ``{"ok": bool, "message": str}``; never raises (the route surfaces
    failures as a structured result, which is friendlier than a 500).
    """
    cfg = get_settings()
    try:
        connector = build_connector(connector_type, settings)
    except ValueError as exc:
        return {"ok": False, "message": str(exc)}
    try:
        await asyncio.wait_for(connector.connect(), timeout=cfg.connector_test_timeout_seconds)
    except asyncio.TimeoutError:
        return {"ok": False, "message": "连接超时（超过设定的测试时限）。"}
    except Exception as exc:  # ConnectorError, AuthError, network…
        # public_error_text keeps a library exception's URL/token out of the
        # API response.
        return {"ok": False, "message": f"连接失败：{public_error_text(exc)}"}
    finally:
        if hasattr(connector, "disconnect"):
            try:
                await connector.disconnect()
            except Exception:  # noqa: S110 — best-effort teardown
                pass
    return {"ok": True, "message": "连接成功。"}


def load_agent_specs(db: Session, organization_id: str) -> list[dict[str, Any]]:
    """Enabled, asset-capable connectors of an org, decrypted.

    Asset-capable connectors feed the Agent; the API guarantees at most one
    per org, so the list is normally length 0 or 1.
    """
    rows = db.scalars(
        select(ConnectorConfig)
        .where(
            ConnectorConfig.organization_id == organization_id,
            ConnectorConfig.enabled.is_(True),
        )
        .order_by(ConnectorConfig.created_at)
    ).all()
    specs: list[dict[str, Any]] = []
    for row in rows:
        if not is_asset_capable(row.connector_type):
            continue
        specs.append(
            {
                "name": row.name,
                "connector_type": row.connector_type,
                "settings": decrypt_settings(row.settings or {}),
                "is_primary": bool(row.is_primary),
            }
        )
    return specs
