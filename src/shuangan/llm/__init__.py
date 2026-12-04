"""LLM abstraction layer — provider-agnostic interface over LiteLLM."""

from shuangan.llm.domestic import (
    DOMESTIC_LLM_PROVIDERS,
    describe_domestic_providers,
    is_domestic_provider,
    resolve_domestic_llm,
    split_model_ref,
)
from shuangan.llm.provider import LLMProvider
from shuangan.llm.tools import BUILTIN_TOOLS, make_tool

__all__ = [
    "BUILTIN_TOOLS",
    "DOMESTIC_LLM_PROVIDERS",
    "LLMProvider",
    "describe_domestic_providers",
    "is_domestic_provider",
    "make_tool",
    "resolve_domestic_llm",
    "split_model_ref",
]
