"""Communication connector implementations."""

from shuangan.connectors.comms.base_enterprise import BaseEnterpriseMessagingConnector
from shuangan.connectors.comms.cli import CliChannel
from shuangan.connectors.comms.email import EmailConnector
from shuangan.connectors.comms.slack import SlackConnector
from shuangan.connectors.comms.telegram import TelegramConnector
from shuangan.connectors.comms.wechat import WeChatConnector, WeChat
from shuangan.connectors.comms.dingtalk import DingTalkConnector, DingTalk
from shuangan.connectors.comms.feishu import FeishuConnector, Feishu, Lark
from shuangan.connectors.comms.types import (
    AFFIRMATION_TOKENS,
    DECLINE_TOKENS,
    IncomingMessage,
    MessageHandler,
    SupportsConfirmation,
    is_affirmation,
    is_decline,
    supports_sync_confirmation,
)

__all__ = [
    "AFFIRMATION_TOKENS",
    "DECLINE_TOKENS",
    "BaseEnterpriseMessagingConnector",
    "CliChannel",
    "EmailConnector",
    "IncomingMessage",
    "MessageHandler",
    "SlackConnector",
    "SupportsConfirmation",
    "TelegramConnector",
    "WeChatConnector",
    "WeChat",
    "DingTalkConnector",
    "DingTalk",
    "FeishuConnector",
    "Feishu",
    "Lark",
    "is_affirmation",
    "is_decline",
    "supports_sync_confirmation",
]
