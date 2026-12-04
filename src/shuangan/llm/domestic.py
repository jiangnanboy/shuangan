"""国产大模型提供商注册表 —— 友好别名 → OpenAI 兼容端点自动解析。

ShuangAn 面向国内环境的一等公民集成：把 ``qwen:``、``wenxin:``、``zhipu:``
等友好别名（以及中文名 ``通义千问:``、``文心一言:``）自动解析为：

* 各家官方 **OpenAI 兼容端点**（``api_base``）—— 统一走 ``openai/<model>``，
  不依赖 LiteLLM 对每家国内提供商的专用前缀；
* 对应**环境变量**里的密钥（如 ``DASHSCOPE_API_KEY`` / ``DEEPSEEK_API_KEY``）；
* 缺省模型名（只写 ``qwen`` 时补全 ``qwen-plus``）。

用户只需：``export DASHSCOPE_API_KEY=...`` 然后 ``LLMProvider(model="qwen:qwen-plus")``。
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class DomesticLLMProvider:
    """一个国产大模型提供商的开箱即用配置。"""

    #: 注册表主键（友好别名，小写）。
    key: str
    #: 展示名（中文）。
    display_name: str
    #: 官方 OpenAI 兼容端点的 base URL。
    api_base: str
    #: 读取密钥时依次尝试的环境变量名。
    env_keys: tuple[str, ...]
    #: 只写别名（不写模型名）时的缺省模型。
    default_model: str
    #: 额外的友好别名（含中文名），可与其 ``key`` 互换。
    aliases: tuple[str, ...] = ()


#: 注册表。key 与 aliases 均可用作 ``provider:model`` 中的 provider。
DOMESTIC_LLM_PROVIDERS: dict[str, DomesticLLMProvider] = {
    p.key: p
    for p in (
        DomesticLLMProvider(
            key="qwen",
            display_name="通义千问 (Qwen)",
            api_base="https://dashscope.aliyuncs.com/compatible-mode/v1",
            env_keys=("DASHSCOPE_API_KEY", "QWEN_API_KEY"),
            default_model="qwen-plus",
            aliases=("通义千问", "tongyi", "dashscope"),
        ),
        DomesticLLMProvider(
            key="deepseek",
            display_name="DeepSeek",
            api_base="https://api.deepseek.com/v1",
            env_keys=("DEEPSEEK_API_KEY",),
            default_model="deepseek-chat",
        ),
        DomesticLLMProvider(
            key="zhipu",
            display_name="智谱 AI (GLM)",
            api_base="https://open.bigmodel.cn/api/paas/v4",
            env_keys=("ZHIPUAI_API_KEY", "ZHIPU_API_KEY"),
            default_model="glm-4",
            aliases=("智谱", "智谱AI", "glm", "chatglm", "bigmodel"),
        ),
        DomesticLLMProvider(
            key="wenxin",
            display_name="文心一言 (百度千帆)",
            api_base="https://qianfan.baidubce.com/v2",
            env_keys=("QIANFAN_API_KEY", "WENXIN_API_KEY"),
            default_model="ernie-4.0",
            aliases=("文心一言", "文心", "qianfan", "ernie", "baidu"),
        ),
        DomesticLLMProvider(
            key="hunyuan",
            display_name="腾讯混元",
            api_base="https://api.hunyuan.cloud.tencent.com/v1",
            env_keys=("HUNYUAN_API_KEY",),
            default_model="hunyuan-pro",
            aliases=("混元", "腾讯混元", "tencent"),
        ),
        DomesticLLMProvider(
            key="moonshot",
            display_name="月之暗面 Kimi",
            api_base="https://api.moonshot.cn/v1",
            env_keys=("MOONSHOT_API_KEY",),
            default_model="moonshot-v1-8k",
            aliases=("kimi", "月之暗面", "moonshot-v1"),
        ),
        DomesticLLMProvider(
            key="minimax",
            display_name="MiniMax",
            api_base="https://api.minimaxi.com/v1",
            env_keys=("MINIMAX_API_KEY",),
            default_model="abab6.5s-chat",
            aliases=("abab",),
        ),
        DomesticLLMProvider(
            key="baichuan",
            display_name="百川智能",
            api_base="https://api.baichuan-ai.com/v1",
            env_keys=("BAICHUAN_API_KEY",),
            default_model="baichuan2-turbo",
            aliases=("百川",),
        ),
        DomesticLLMProvider(
            key="stepfun",
            display_name="阶跃星辰",
            api_base="https://api.stepfun.com/v1",
            env_keys=("STEPFUN_API_KEY",),
            default_model="step-1-8k",
            aliases=("阶跃星辰", "step"),
        ),
    )
}

#: 别名 → 注册表 key 的反查索引（含 key 自身）。
_ALIAS_INDEX: dict[str, str] = {}
for _provider in DOMESTIC_LLM_PROVIDERS.values():
    _ALIAS_INDEX[_provider.key] = _provider.key
    for _alias in _provider.aliases:
        _ALIAS_INDEX[_alias] = _provider.key


def split_model_ref(model: str) -> tuple[str, str]:
    """把 ``"provider:model"`` 拆成 ``(provider, model)``。

    ``"qwen"`` 视为 provider 为 ``qwen``、model 为空；``"qwen:qwen-plus"``
    拆成 ``("qwen", "qwen-plus")``。不含 ``:`` 时整个字符串是 provider。
    """
    model = (model or "").strip()
    if not model:
        return "", ""
    if ":" in model:
        provider, _, name = model.partition(":")
        return provider.strip(), name.strip()
    return model.strip(), ""


def is_domestic_provider(provider: str) -> bool:
    """provider（或其中文别名）是否在国产注册表中。"""
    return provider in _ALIAS_INDEX


def resolve_domestic_llm(provider: str, model_name: str = "") -> dict[str, Any]:
    """把友好别名解析为 LiteLLM 可直接调用的参数。

    Args:
        provider: 友好别名（如 ``"qwen"`` 或 ``"通义千问"``）。
        model_name: 模型名（如 ``"qwen-plus"``）；为空时用该家的缺省模型。

    Returns:
        含 ``model``（LiteLLM 用的 ``openai/<model>``）、``api_base``（官方
        OpenAI 兼容端点）和 ``api_key``（读到的密钥，可能为 ``None``）的 dict。
    """
    key = _ALIAS_INDEX[provider]
    entry = DOMESTIC_LLM_PROVIDERS[key]
    resolved_model = model_name or entry.default_model
    return {
        "provider_key": key,
        "display_name": entry.display_name,
        "model": f"openai/{resolved_model}",
        "api_base": entry.api_base,
        "api_key": _read_first_env(entry.env_keys),
    }


def _read_first_env(env_keys: tuple[str, ...]) -> str | None:
    """返回第一个已设置且非空的环境变量的值，否则 ``None``。"""
    for key in env_keys:
        value = os.environ.get(key, "")
        if value.strip():
            return value.strip()
    return None


def describe_domestic_providers() -> str:
    """一行一段的可读描述，供文档/CLI 展示。"""
    lines = []
    for entry in DOMESTIC_LLM_PROVIDERS.values():
        alias_text = f"（别名: {', '.join(entry.aliases)}）" if entry.aliases else ""
        env_text = " / ".join(entry.env_keys)
        lines.append(
            f"{entry.key}: {entry.display_name} | base={entry.api_base} | "
            f"env={env_text}{alias_text}"
        )
    return "\n".join(lines)
