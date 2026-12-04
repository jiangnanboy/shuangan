"""Configuration schema — pydantic models for validating shuangan.yaml."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ConnectorConfig(BaseModel):
    """Configuration for a single connector instance."""

    type: str = Field(..., description="Connector type (e.g. 'generic_cmms', 'opcua')")
    enabled: bool = Field(default=True)
    primary: bool = Field(
        default=False,
        description=(
            "Mark as the primary CMMS, which every CMMS call goes to. Only an enabled "
            "connector that reads assets can be primary; required when more than one "
            "such connector is enabled"
        ),
    )
    settings: dict[str, Any] = Field(
        default_factory=dict,
        description="Connector-specific settings",
    )

    model_config = {"extra": "allow"}


class LLMConfig(BaseModel):
    """Configuration for the LLM provider."""

    provider: str = Field(
        default="ollama:llama3",
        description="Provider and model in 'provider:model' format",
    )
    temperature: float = Field(default=0.1, ge=0, le=2)
    max_tokens: int = Field(default=4096, ge=1)

    model_config = {"extra": "allow"}


class PlantConfig(BaseModel):
    """Configuration for the plant (top-level asset container)."""

    name: str = Field(default="Default Plant", description="Plant name")
    location: str = Field(default="", description="Plant location")


class ChannelConfig(BaseModel):
    """Configuration for a communication channel."""

    type: str = Field(..., description="Channel type (e.g. 'cli', 'telegram', 'slack')")
    settings: dict[str, Any] = Field(
        default_factory=dict,
        description="Channel-specific settings",
    )


class McpConfig(BaseModel):
    """Configuration for the MCP server layer."""

    enable_vendor_tools: bool = Field(
        default=False,
        description="Register vendor-specific escape-hatch tools (non-portable)",
    )
    token_verifier_class: str = Field(
        default="",
        description=(
            "Dotted path to a custom TokenVerifier class under the 'shuangan.' "
            "namespace (e.g. 'shuangan.contrib.auth.VaultTokenVerifier'); other "
            "namespaces are refused. When set, replaces the default static "
            "bearer token verifier."
        ),
    )
    allowed_hosts: list[str] = Field(
        default_factory=lambda: [
            "localhost",
            "localhost:*",
            "127.0.0.1",
            "127.0.0.1:*",
            "[::1]",
            "[::1]:*",
        ],
        description=(
            "Host header values the streamable-http transport accepts "
            "(DNS-rebinding defense). 'name:*' matches any port; a bare name "
            "matches a Host sent without a port, as a TLS-terminating proxy "
            "forwards it. Add the host clients (or your proxy) actually send."
        ),
    )
    allowed_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost",
            "https://localhost",
            "http://localhost:*",
            "https://localhost:*",
            "http://127.0.0.1",
            "https://127.0.0.1",
            "http://127.0.0.1:*",
            "https://127.0.0.1:*",
            "http://[::1]",
            "https://[::1]",
            "http://[::1]:*",
            "https://[::1]:*",
        ],
        description=(
            "Origin header values the streamable-http transport accepts from "
            "browser-based clients (DNS-rebinding defense); requests without "
            "an Origin header are not affected."
        ),
    )

    model_config = {"extra": "allow"}


class shuanganConfig(BaseModel):
    """Top-level shuangan configuration.

    Example YAML::

        name: "Maintenance Assistant"
        plant:
          name: "North Plant"
        connectors:
          cmms:
            type: generic_cmms
            primary: true
            settings:
              data_dir: "./sample_data/cmms"
        channels:
          - type: cli
        llm:
          provider: "ollama:llama3"
        sandbox: false
    """

    name: str = Field(default="shuangan Agent", description="Agent name")
    description: str = Field(
        default="Maintenance AI assistant",
        description="Agent description",
    )
    plant: PlantConfig = Field(default_factory=PlantConfig)
    connectors: dict[str, ConnectorConfig] = Field(
        default_factory=dict,
        description="Named connector configurations",
    )
    channels: list[ChannelConfig] = Field(
        default_factory=list,
        description="Communication channels (defaults to CLI if empty)",
    )
    llm: LLMConfig = Field(default_factory=LLMConfig)
    mcp: McpConfig = Field(default_factory=McpConfig)
    sandbox: bool = Field(
        default=False, description="Enable sandbox mode (writes are logged, not executed)"
    )
    confirmations: bool = Field(
        default=True,
        description=(
            "Require human confirmation before executing write/mutation tool "
            "calls (default True). Set false for autonomous writes."
        ),
    )
    logging: dict[str, Any] = Field(
        default_factory=dict,
        description="Logging configuration overrides",
    )

    model_config = {"extra": "allow"}
