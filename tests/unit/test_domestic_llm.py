"""Tests for the domestic LLM provider registry (ShuangAn 自有集成)."""

from __future__ import annotations

import pytest

from shuangan.llm.domestic import (
    DOMESTIC_LLM_PROVIDERS,
    describe_domestic_providers,
    is_domestic_provider,
    resolve_domestic_llm,
    split_model_ref,
)


class TestSplitModelRef:
    def test_provider_model(self) -> None:
        assert split_model_ref("qwen:qwen-plus") == ("qwen", "qwen-plus")

    def test_provider_only(self) -> None:
        assert split_model_ref("qwen") == ("qwen", "")

    def test_chinese_alias(self) -> None:
        assert split_model_ref("通义千问:qwen-max") == ("通义千问", "qwen-max")

    def test_empty(self) -> None:
        assert split_model_ref("") == ("", "")

    def test_whitespace_is_stripped(self) -> None:
        assert split_model_ref("  qwen : qwen-plus  ") == ("qwen", "qwen-plus")

    def test_first_colon_only(self) -> None:
        # Ollama 标签含冒号（llama3:8b）——只切第一个冒号。
        assert split_model_ref("ollama:llama3:8b") == ("ollama", "llama3:8b")


class TestIsDomesticProvider:
    def test_registry_key(self) -> None:
        assert is_domestic_provider("qwen") is True
        assert is_domestic_provider("deepseek") is True

    def test_chinese_alias(self) -> None:
        assert is_domestic_provider("通义千问") is True
        assert is_domestic_provider("智谱") is True

    def test_unknown(self) -> None:
        assert is_domestic_provider("openai") is False
        assert is_domestic_provider("ollama") is False
        assert is_domestic_provider("anthropic") is False


class TestResolveDomesticLlm:
    def test_qwen_resolves_to_openai_prefix(self) -> None:
        r = resolve_domestic_llm("qwen", "qwen-plus")
        assert r["model"] == "openai/qwen-plus"
        assert r["api_base"] == "https://dashscope.aliyuncs.com/compatible-mode/v1"

    def test_default_model_when_missing(self) -> None:
        r = resolve_domestic_llm("qwen")
        assert r["model"] == "openai/qwen-plus"

    def test_deepseek(self) -> None:
        r = resolve_domestic_llm("deepseek", "deepseek-chat")
        assert r["model"] == "openai/deepseek-chat"
        assert r["api_base"] == "https://api.deepseek.com/v1"

    def test_chinese_alias_resolves(self) -> None:
        r = resolve_domestic_llm("通义千问", "qwen-max")
        assert r["model"] == "openai/qwen-max"
        assert r["api_base"] == "https://dashscope.aliyuncs.com/compatible-mode/v1"

    def test_api_key_read_from_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("DASHSCOPE_API_KEY", "sk-env-key")
        r = resolve_domestic_llm("qwen", "qwen-plus")
        assert r["api_key"] == "sk-env-key"

    def test_second_env_key_used_as_fallback(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("DASHSCOPE_API_KEY", raising=False)
        monkeypatch.setenv("QWEN_API_KEY", "sk-qwen-key")
        r = resolve_domestic_llm("qwen", "qwen-plus")
        assert r["api_key"] == "sk-qwen-key"

    def test_no_env_key_returns_none(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("DASHSCOPE_API_KEY", raising=False)
        monkeypatch.delenv("QWEN_API_KEY", raising=False)
        r = resolve_domestic_llm("qwen", "qwen-plus")
        assert r["api_key"] is None


class TestRegistryIntegrity:
    def test_nine_providers(self) -> None:
        assert len(DOMESTIC_LLM_PROVIDERS) == 9

    def test_required_fields_present(self) -> None:
        for key, entry in DOMESTIC_LLM_PROVIDERS.items():
            assert entry.key == key
            assert entry.display_name
            assert entry.api_base.startswith("https://")
            assert entry.env_keys
            assert entry.default_model

    def test_no_duplicate_aliases(self) -> None:
        seen: set[str] = set()
        for entry in DOMESTIC_LLM_PROVIDERS.values():
            for alias in (entry.key, *entry.aliases):
                assert alias not in seen, f"duplicate alias {alias!r}"
                seen.add(alias)

    def test_all_resolvable(self) -> None:
        for key in DOMESTIC_LLM_PROVIDERS:
            r = resolve_domestic_llm(key)
            assert r["model"].startswith("openai/")
            assert r["api_base"].startswith("https://")


class TestDescribeDomesticProviders:
    def test_one_line_per_provider(self) -> None:
        text = describe_domestic_providers()
        lines = [l for l in text.splitlines() if l.strip()]
        assert len(lines) == 9
        assert "通义千问" in text
        assert "DeepSeek" in text
