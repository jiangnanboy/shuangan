"""Agent layer — runtime, prompt engineering, and entity resolution."""

from shuangan.agent.entity_resolver import EntityResolver, ResolvedEntity
from shuangan.agent.runtime import Agent

__all__ = ["Agent", "EntityResolver", "ResolvedEntity"]
