"""
Eden domain engine: planner, nutrition, fasting, portions, meal composition, batch cooking,
supplements, routines and weekly review.

A port of the app's TypeScript package (eden-wellness-jgoal-app, packages/domain), which is the
reference: tests/test_app_parity.py checks this engine against plans recorded from it. Both must
exist: the phone plans offline, and the backend needs the same engine for the coach.

Profiles, recipes and plans are plain dicts with the app's camelCase keys, so they compare and
serialize exactly like the TypeScript objects. Plan times are minutes from 00:00 of the plan day
(1440 or more falls on the next calendar day).
"""
from core.domain.planner import plan_week, weekly_metrics

__all__ = ["plan_week", "weekly_metrics"]
