"""
Eden's coach: a language model with the person's plan as tools, on whichever provider core.llm is set to.

A port of the app's coach (eden-wellness-jgoal-app, apps/api/src/coach), the reference: same prompt,
tools, safety routing and server-sent events. tests/test_coach_parity.py checks the prompt, context
and tool definitions against an export of the app's.
"""
