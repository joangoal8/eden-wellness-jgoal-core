"""
Which provider serves the models, chosen by settings (LLM_PROVIDER). Adding one is an adapter implementing
core.llm.port.ChatModel, its credentials in Settings, and an entry here; nothing in the coach changes.
"""
from typing import Callable

from core.config import Settings
from core.llm.port import ChatModel


def _anthropic(settings: Settings) -> Callable[[str], ChatModel]:
    from anthropic import AsyncAnthropic

    from core.llm.anthropic import AnthropicChatModel

    client = AsyncAnthropic(api_key=settings.anthropic_api_key)
    return lambda model: AnthropicChatModel(client, model)


PROVIDERS: dict[str, tuple[Callable[[Settings], bool], Callable[[Settings], Callable[[str], ChatModel]]]] = {
    "anthropic": (lambda settings: bool(settings.anthropic_api_key), _anthropic),
}


def is_configured(settings: Settings) -> bool:
    """Whether the chosen provider has its credentials; without them the coach answers 503."""
    return PROVIDERS[settings.llm_provider][0](settings)


def chat_models(settings: Settings) -> Callable[[str], ChatModel]:
    """A factory of models by name on the chosen provider, sharing one client."""
    return PROVIDERS[settings.llm_provider][1](settings)
