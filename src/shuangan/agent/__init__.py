"""Agent layer — runtime, prompt engineering, and entity resolution."""

from shuangan.agent.entity_resolver import EntityResolver, ResolvedEntity
from shuangan.agent.runtime import Agent
from shuangan.domain.citation import AgentResponse, Citation

__all__ = [
    "Agent",
    "AgentResponse",
    "Citation",
    "EntityResolver",
    "ResolvedEntity",
]
