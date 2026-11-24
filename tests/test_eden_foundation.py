"""Guards for running Eden on the database shared with Goalytics."""
import importlib.util
from pathlib import Path

from sqlmodel import SQLModel

from core.main import app
from core.routers.auth import UserProfileResponse

ROOT = Path(__file__).resolve().parents[1]


def test_every_table_uses_eden_prefix():
    assert SQLModel.metadata.tables
    assert all(name.startswith("eden_") for name in SQLModel.metadata.tables)


def test_baseline_covers_models_and_enables_rls():
    path = ROOT / "alembic/versions/e001_eden_baseline.py"
    spec = importlib.util.spec_from_file_location("eden_baseline", path)
    baseline = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(baseline)
    assert set(baseline.EDEN_TABLES) == set(SQLModel.metadata.tables)
    assert "ENABLE ROW LEVEL SECURITY" in path.read_text()


def test_only_eden_routes_are_mounted():
    paths = {route.path for route in app.routes}
    assert "/api/auth/me" in paths
    assert "/api/chat_sse" in paths
    assert not any(
        word in path
        for path in paths
        for word in ("replays", "teams", "pokedex", "showdown", "damage", "meta/", "subscriptions", "webhooks")
    )


def test_profile_has_no_billing_fields():
    fields = set(UserProfileResponse.model_fields) | set(SQLModel.metadata.tables["eden_user_profiles"].columns.keys())
    assert not {f for f in fields if "subscription" in f or "stripe" in f or "trial" in f}
