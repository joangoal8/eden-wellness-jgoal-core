"""
Parity of the coach (core.coach) with the app's, the reference: prompt, rendered context and the
tool definitions sent to the API.

tests/coach_fixtures/app_coach.json is exported from the app by scripts/coach_parity/export_coach.mts:
re-export it whenever the app's coach changes. Lists and text taken from the content catalogs
(evidence and supplement ids, supplement names) are the backend's own; tests/test_content.py covers them.
"""
import json
from pathlib import Path

from core.coach.agent import tool_spec
from core.llm.anthropic import to_anthropic_tool
from core.coach.prompt import COACH_SYSTEM_PROMPT, PROMPT_VERSION, render_user_context
from core.coach.tools import ToolContext, build_coach_tools
from core.content import library

APP = json.loads((Path(__file__).parent / "coach_fixtures" / "app_coach.json").read_text(encoding="utf-8"))
CATALOG_ENUMS = {"get_evidence": ("topic", library.evidence), "get_supplement_info": ("supplement_id", library.supplements)}


def tools(eating_support: bool) -> list[dict]:
    context = ToolContext(state=APP["state"], today="2026-11-24", eating_support=eating_support, journal=None, emit=lambda event: None)
    return [to_anthropic_tool(tool_spec(tool)) for tool in build_coach_tools(context)]


def with_backend_catalog(context: str) -> str:
    """The app's context with supplement names from the backend's catalog."""
    start, end = context.index("{"), context.rindex("}") + 1
    data = json.loads(context[start:end])
    for item in data["supplements"]:
        item["name"] = library.supplements().get(item["id"], {}).get("title", "unknown")
    return f"{context[:start]}{json.dumps(data, indent=1, ensure_ascii=False)}{context[end:]}"


def test_prompt_is_the_apps():
    assert PROMPT_VERSION == APP["promptVersion"]
    assert COACH_SYSTEM_PROMPT == APP["systemPrompt"]


def test_context_is_rendered_like_the_apps():
    assert render_user_context(APP["state"], "2026-11-24", "Europe/Madrid", False) == with_backend_catalog(APP["contexts"]["default"])
    assert render_user_context(APP["state"], "2026-11-24", "Europe/Madrid", True, True) == with_backend_catalog(
        APP["contexts"]["eatingSupportShared"]
    )


def test_tool_definitions_are_the_apps():
    ours = tools(False)
    assert [tool["name"] for tool in ours] == [tool["name"] for tool in APP["tools"]]
    for mine, app in zip(ours, APP["tools"]):
        if mine["name"] in CATALOG_ENUMS:
            field, catalog = CATALOG_ENUMS[mine["name"]]
            assert mine["input_schema"]["properties"][field]["enum"] == list(catalog())
            app = json.loads(json.dumps(app))
            app["input_schema"]["properties"][field]["enum"] = list(catalog())
        assert mine == app


def test_eating_support_drops_the_same_tools():
    assert [tool["name"] for tool in tools(True)] == APP["eatingSupportToolNames"]
