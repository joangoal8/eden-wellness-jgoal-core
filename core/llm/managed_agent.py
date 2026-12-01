"""
Creating, updating and verifying a Claude Managed Agent (as Nestra's core/services/agents/shared/managed_agent).

Provider mechanics only, the same for any agent. What makes an agent that agent (model, prompt, tools,
skills) lives in its own managed_agent/agent_registry.py, the single source of truth; the deployed agent is
changed only by running that registry with --update.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

import anthropic

from core.config import get_settings

logger = logging.getLogger(__name__)

# The API's ceiling on `system`, and the margin kept below it so the limit is hit in review, not at deploy
MAX_SYSTEM_PROMPT_CHARS = 100_000
SYSTEM_PROMPT_HEADROOM_CHARS = 1_000
# Anthropic's limit on a tool description
MAX_TOOL_DESCRIPTION_CHARS = 1_024


def prompt_headroom(prompt: str) -> int:
    """Characters left before the budget; negative when over."""
    return MAX_SYSTEM_PROMPT_CHARS - SYSTEM_PROMPT_HEADROOM_CHARS - len(prompt)


@dataclass(frozen=True)
class AgentDefinition:
    """Everything that makes one agent that agent. A definition that cannot deploy is not constructible."""

    name: str
    model: dict[str, Any]
    instructions: str
    tools: list[dict[str, Any]]
    skills: list[dict[str, Any]] = field(default_factory=list)
    # The environment variable holding the deployed agent's id, named in every message that needs it
    env_var: str = ""

    def __post_init__(self) -> None:
        if prompt_headroom(self.instructions) < 0:
            raise ValueError(
                f"System prompt is {len(self.instructions):,} characters; the API limit is {MAX_SYSTEM_PROMPT_CHARS:,} "
                f"and {SYSTEM_PROMPT_HEADROOM_CHARS:,} are kept as headroom."
            )
        if not self.tools:
            raise ValueError(f"Agent {self.name!r} declares no tools.")
        names = [tool["name"] for tool in self.tools if tool.get("type") == "custom"]
        duplicates = {name for name in names if names.count(name) > 1}
        if duplicates:
            # The API keeps one of them, and the dispatcher would run a handler for a schema nobody registered
            raise ValueError(f"Agent {self.name!r} declares duplicate custom tools: {sorted(duplicates)}.")
        too_long = [tool["name"] for tool in self.tools if len(tool.get("description", "")) > MAX_TOOL_DESCRIPTION_CHARS]
        if too_long:
            raise ValueError(f"Tool descriptions over {MAX_TOOL_DESCRIPTION_CHARS} characters: {too_long}.")

    @property
    def custom_tool_names(self) -> frozenset[str]:
        """What the registry and the session handler's dispatcher must agree on: a mismatch hangs a turn."""
        return frozenset(tool["name"] for tool in self.tools if tool.get("type") == "custom")


def client() -> anthropic.AsyncAnthropic:
    """A client per call, so importing this module never requires an API key."""
    settings = get_settings()
    # An API key not scoped to a workspace must name one; the agent and its sessions must share it
    headers = {"anthropic-workspace-id": settings.anthropic_workspace_id} if settings.anthropic_workspace_id else None
    return anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key, default_headers=headers)


def _field(item: Any, name: str) -> Any:
    """SDK versions return model objects or dicts."""
    return item.get(name) if isinstance(item, dict) else getattr(item, name, None)


async def create_agent(definition: AgentDefinition) -> str:
    """Create the agent and print its id. Anthropic does not deduplicate by name: run it once, by hand."""
    agent = await client().beta.agents.create(
        name=definition.name,
        model=definition.model,
        system=definition.instructions,
        tools=definition.tools,
        skills=definition.skills,
    )
    logger.info("Created Managed Agent %s (%s)", definition.name, agent.id)
    print(f"\nAgent created: {agent.id}")
    if definition.env_var:
        print(f"\nAdd to .env:\n  {definition.env_var}={agent.id}\n")
    print(f"   prompt: {len(definition.instructions):,} chars ({prompt_headroom(definition.instructions):,} of headroom)")
    return agent.id


async def update_agent(agent_id: str, definition: AgentDefinition) -> None:
    """Push the definition to the deployed agent. The current version is sent as an optimistic concurrency check."""
    api = client()
    current = await api.beta.agents.retrieve(agent_id)
    await api.beta.agents.update(
        agent_id,
        version=current.version,
        name=definition.name,
        model=definition.model,
        system=definition.instructions,
        tools=definition.tools,
        skills=definition.skills,
    )
    logger.info("Updated Managed Agent %s (version %s -> %s)", agent_id, current.version, current.version + 1)
    print(f"\nAgent updated: {agent_id} (version {current.version} -> {current.version + 1})")
    print(f"   tools: {sorted(definition.custom_tool_names)}")
    print(f"   prompt: {len(definition.instructions):,} chars ({prompt_headroom(definition.instructions):,} of headroom)")


async def ensure_agent(agent_id: str, definition: AgentDefinition) -> bool:
    """
    Check at boot that the deployed agent exists and carries every tool the repository declares. Returns False
    instead of raising: the rest of the API keeps working, and the coach falls back or fails on its own.
    """
    if not agent_id:
        logger.warning("%s is not set: the coach runs without the Managed Agent", definition.env_var)
        return False
    try:
        agent = await client().beta.agents.retrieve(agent_id)
    except anthropic.AnthropicError as error:
        logger.error("Could not verify %s=%s: %s", definition.env_var, agent_id, error)
        return False
    deployed = frozenset(
        str(_field(tool, "name")) for tool in (agent.tools or []) if _field(tool, "type") == "custom"
    )
    missing = definition.custom_tool_names - deployed
    if missing:
        logger.error("Managed Agent %s is missing tools %s: run its agent_registry with --update", agent_id, sorted(missing))
        return False
    logger.info("Managed Agent verified: %s (%s tools)", agent_id, len(deployed))
    return True


async def find_or_create_environment(api: anthropic.AsyncAnthropic, name: str) -> str:
    """
    One environment per agent, reused across sessions and restarts. Names are not unique in the API, so a blind
    create would add one per boot. Networking is `limited` with nothing allowed: every tool runs in our process.
    """
    async for environment in await api.beta.environments.list(limit=100):
        if environment.name == name:
            return environment.id
    environment = await api.beta.environments.create(name=name, config={"type": "cloud", "networking": {"type": "limited"}})
    logger.info("Created Managed Agents environment %s (%s)", name, environment.id)
    return environment.id
