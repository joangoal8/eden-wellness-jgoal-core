"""
AI Insights service with model-agnostic provider support.
Supports OpenAI, Google Gemini, and Anthropic Claude.
"""
import json
from abc import ABC, abstractmethod
from typing import Any, AsyncGenerator

from core.config import get_settings

settings = get_settings()


# Prompt templates
REPLAY_ANALYSIS_SYSTEM = """You are an expert Pokémon VGC analyst. Analyze the following battle data and provide:
1. Key turning points
2. Tera type effectiveness
3. Lead matchup assessment
4. Suggestions for improvement
Be concise but insightful. Reference specific turns when relevant."""

TEAM_ANALYSIS_SYSTEM = """You are a VGC team building expert. Analyze this team for:
1. Type coverage gaps
2. Speed tier analysis
3. Common threats not addressed
4. Synergy between team members
Provide actionable suggestions."""

LEAD_PREDICTION_SYSTEM = """You are a VGC lead prediction expert. Based on historical data and team composition, predict:
1. Most likely opponent lead pairs
2. Recommended counter-leads
3. Key turn 1 plays to prepare for
Be specific and tactical."""


class AIProvider(ABC):
    """Abstract base class for AI providers."""
    
    @abstractmethod
    async def stream_completion(
        self,
        system_prompt: str,
        user_message: str,
        **kwargs
    ) -> AsyncGenerator[str, None]:
        """Stream completion chunks from the provider."""
        ...


class OpenAIProvider(AIProvider):
    """OpenAI GPT provider."""
    
    def __init__(self, api_key: str):
        from openai import AsyncOpenAI
        self.client = AsyncOpenAI(api_key=api_key)
    
    async def stream_completion(
        self,
        system_prompt: str,
        user_message: str,
        model: str = "gpt-4-turbo",
        **kwargs
    ) -> AsyncGenerator[str, None]:
        stream = await self.client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
            stream=True,
            **kwargs
        )
        
        async for chunk in stream:
            if chunk.choices[0].delta.content:
                yield chunk.choices[0].delta.content


class GeminiProvider(AIProvider):
    """Google Gemini provider."""
    
    def __init__(self, api_key: str):
        import google.generativeai as genai
        genai.configure(api_key=api_key)
        self.genai = genai
    
    async def stream_completion(
        self,
        system_prompt: str,
        user_message: str,
        model: str = "gemini-1.5-pro",
        **kwargs
    ) -> AsyncGenerator[str, None]:
        model_instance = self.genai.GenerativeModel(
            model_name=model,
            system_instruction=system_prompt,
        )
        
        response = await model_instance.generate_content_async(
            user_message,
            stream=True,
        )
        
        async for chunk in response:
            if chunk.text:
                yield chunk.text


class AnthropicProvider(AIProvider):
    """Anthropic Claude provider."""
    
    def __init__(self, api_key: str):
        from anthropic import AsyncAnthropic
        self.client = AsyncAnthropic(api_key=api_key)
    
    async def stream_completion(
        self,
        system_prompt: str,
        user_message: str,
        model: str = "claude-3-5-sonnet-20241022",
        **kwargs
    ) -> AsyncGenerator[str, None]:
        async with self.client.messages.stream(
            model=model,
            max_tokens=2048,
            system=system_prompt,
            messages=[{"role": "user", "content": user_message}],
        ) as stream:
            async for text in stream.text_stream:
                yield text


class AIInsightsService:
    """Service for AI-powered insights with SSE streaming."""
    
    def __init__(self, provider_name: str | None = None):
        self.provider = self._create_provider(provider_name or settings.default_ai_provider)
    
    def _create_provider(self, provider_name: str) -> AIProvider:
        """Create the appropriate AI provider."""
        if provider_name == "openai":
            if not settings.openai_api_key:
                raise ValueError("OpenAI API key not configured")
            return OpenAIProvider(settings.openai_api_key)
        
        elif provider_name == "gemini":
            if not settings.google_api_key:
                raise ValueError("Google API key not configured")
            return GeminiProvider(settings.google_api_key)
        
        elif provider_name == "anthropic":
            if not settings.anthropic_api_key:
                raise ValueError("Anthropic API key not configured")
            return AnthropicProvider(settings.anthropic_api_key)
        
        else:
            raise ValueError(f"Unknown AI provider: {provider_name}")
    
    async def stream_replay_analysis(
        self, replay_data: dict[str, Any]
    ) -> AsyncGenerator[dict[str, Any], None]:
        """Stream analysis of a replay."""
        yield {"event": "thinking", "data": {"status": "Analyzing team composition..."}}
        
        # Format replay for LLM
        user_message = self._format_replay_for_analysis(replay_data)
        
        yield {"event": "thinking", "data": {"status": "Generating insights..."}}
        
        full_text = ""
        async for chunk in self.provider.stream_completion(
            REPLAY_ANALYSIS_SYSTEM, user_message
        ):
            full_text += chunk
            yield {"event": "chunk", "data": {"text": chunk}}
        
        yield {"event": "done", "data": {"status": "complete", "full_analysis": full_text}}
    
    async def stream_team_analysis(
        self, team_data: list[dict[str, Any]]
    ) -> AsyncGenerator[dict[str, Any], None]:
        """Stream analysis of a team composition."""
        yield {"event": "thinking", "data": {"status": "Analyzing team synergy..."}}
        
        user_message = self._format_team_for_analysis(team_data)
        
        full_text = ""
        async for chunk in self.provider.stream_completion(
            TEAM_ANALYSIS_SYSTEM, user_message
        ):
            full_text += chunk
            yield {"event": "chunk", "data": {"text": chunk}}
        
        yield {"event": "done", "data": {"status": "complete", "full_analysis": full_text}}
    
    async def stream_lead_prediction(
        self, opponent_team: list[str], historical_data: dict[str, Any] | None = None
    ) -> AsyncGenerator[dict[str, Any], None]:
        """Stream lead predictions based on opponent team."""
        yield {"event": "thinking", "data": {"status": "Analyzing opponent team..."}}
        
        user_message = f"""Opponent team: {', '.join(opponent_team)}

Based on the team composition, predict the most likely lead pairs and provide tactical advice."""
        
        if historical_data:
            user_message += f"\n\nHistorical matchup data: {json.dumps(historical_data)}"
        
        full_text = ""
        async for chunk in self.provider.stream_completion(
            LEAD_PREDICTION_SYSTEM, user_message
        ):
            full_text += chunk
            yield {"event": "chunk", "data": {"text": chunk}}
        
        yield {"event": "done", "data": {"status": "complete", "full_analysis": full_text}}
    
    def _format_replay_for_analysis(self, replay: dict[str, Any]) -> str:
        """Format replay data for LLM analysis."""
        p1 = replay.get("players", {}).get("p1", {})
        p2 = replay.get("players", {}).get("p2", {})
        
        return f"""Battle Format: {replay.get('format', 'Unknown')}
Turns: {replay.get('turns', 0)}
Winner: {replay.get('winner', 'Unknown')}

Player 1 ({p1.get('name', 'P1')}):
- Team: {', '.join(p.get('species', '') for p in p1.get('team', []))}
- Leads: {', '.join(p1.get('leads', []))}

Player 2 ({p2.get('name', 'P2')}):
- Team: {', '.join(p.get('species', '') for p in p2.get('team', []))}
- Leads: {', '.join(p2.get('leads', []))}

Analytics:
{json.dumps(replay.get('analytics', {}), indent=2)}

Provide detailed analysis of this battle."""
    
    def _format_team_for_analysis(self, team: list[dict[str, Any]]) -> str:
        """Format team data for LLM analysis."""
        lines = ["Team Composition:", ""]
        
        for i, pokemon in enumerate(team, 1):
            lines.append(f"{i}. {pokemon.get('species', 'Unknown')}")
            if pokemon.get('ability'):
                lines.append(f"   Ability: {pokemon['ability']}")
            if pokemon.get('item'):
                lines.append(f"   Item: {pokemon['item']}")
            if pokemon.get('tera_type'):
                lines.append(f"   Tera Type: {pokemon['tera_type']}")
            if pokemon.get('moves'):
                lines.append(f"   Moves: {', '.join(pokemon['moves'])}")
            lines.append("")
        
        lines.append("Provide a comprehensive team analysis.")
        return "\n".join(lines)
