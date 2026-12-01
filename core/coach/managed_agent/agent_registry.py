"""
The Eden Coach Managed Agent's definition: the single source of truth for its system prompt, tools and
skills (as Nestra's managed_agent/agent_registry.py). There is no YAML or JSON snapshot of it.

- System prompt: the coach's prompt (core.coach.prompt), the psychological support policy of EDEN's psychology
  context package (core/content/psychology/prompts/01_system_prompt.md) and psychology_in_eden.md, which says
  how that policy applies in Eden. Edit those, never a copy.
- Tools: the coach's tools (core.coach.tools) and the psychology knowledge tools (core.coach.psychology), all
  custom tools run by this server. Custom tools are not strict, so their schemas keep the bounds the Messages
  API engine strips; the handler validates every input with the tool's model either way.
- Skills: none.

Changes reach the deployed agent only when pushed:

    python -m core.coach.managed_agent.agent_registry           # create it once; prints EDEN_COACH_AGENT_ID
    python -m core.coach.managed_agent.agent_registry --update  # push the current definition
"""
from __future__ import annotations

import logging
from pathlib import Path

from core.coach.prompt import COACH_SYSTEM_PROMPT
from core.coach.psychology import build_psychology_tools
from core.coach.tools import CoachTool, ToolContext, build_coach_tools
from core.config import get_settings
from core.content import knowledge
from core.llm.managed_agent import AgentDefinition, create_agent, ensure_agent, prompt_headroom, update_agent

logger = logging.getLogger(__name__)

AGENT_NAME = "Eden Coach"
ENV_VAR = "EDEN_COACH_AGENT_ID"
# As the Messages API engine (core.coach.agent)
EFFORT = "medium"

BRIDGE_PATH = Path(__file__).parent / "psychology_in_eden.md"


def instructions() -> str:
    return (
        f"{COACH_SYSTEM_PROMPT}\n\n"
        f"<psychological_support_policy>\n{knowledge.support_prompt()}</psychological_support_policy>\n\n"
        f"{BRIDGE_PATH.read_text(encoding='utf-8')}"
    )


def dispatched_tools() -> list[CoachTool]:
    """
    Every tool the agent may call, in a fixed order. A turn offers a subset (eating support removes the nutrition
    estimate); the agent cannot have per-person tools, so the handler answers a withheld tool with an error.
    Tool definitions do not depend on the person, only their results do.
    """
    neutral = ToolContext(state={"profile": {}}, today="", eating_support=False, journal=None, emit=lambda event: None)
    return [*build_coach_tools(neutral), *build_psychology_tools()]


def _build_tools() -> list[dict]:
    return [
        {"type": "custom", "name": tool.name, "description": tool.description, "input_schema": tool.input_schema}
        for tool in dispatched_tools()
    ]


def _build_skills() -> list[dict]:
    """None: every capability is a custom tool over the person's own data."""
    return []


def definition() -> AgentDefinition:
    return AgentDefinition(
        name=AGENT_NAME,
        model={"id": get_settings().coach_model, "effort": EFFORT},
        instructions=instructions(),
        tools=_build_tools(),
        skills=_build_skills(),
        env_var=ENV_VAR,
    )


async def create() -> str:
    return await create_agent(definition())


async def update(agent_id: str) -> None:
    await update_agent(agent_id, definition())


async def ensure(agent_id: str) -> bool:
    return await ensure_agent(agent_id, definition())


if __name__ == "__main__":
    import asyncio
    import sys

    logging.basicConfig(level=logging.INFO)
    settings = get_settings()
    if not settings.anthropic_api_key:
        print("ANTHROPIC_API_KEY is not set in .env")
        raise SystemExit(1)
    if "--update" in sys.argv:
        if not settings.eden_coach_agent_id:
            print(f"{ENV_VAR} is not set in .env")
            raise SystemExit(1)
        asyncio.run(update(settings.eden_coach_agent_id))
    else:
        if settings.eden_coach_agent_id:
            print(f"{ENV_VAR} is already set: use --update, or unset it to create another agent")
            raise SystemExit(1)
        prompt = instructions()
        print(f"Prompt: {len(prompt):,} chars ({prompt_headroom(prompt):,} of headroom)")
        asyncio.run(create())
