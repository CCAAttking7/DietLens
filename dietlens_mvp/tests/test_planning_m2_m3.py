from datetime import date, timedelta
import json
from pathlib import Path
import sqlite3

import pytest

from dietlens_mvp import InMemoryStore, SQLiteStore
from dietlens_mvp.models import ActiveMealSlotRef, InventoryItem, Plan, PlanItem, Profile
from dietlens_mvp.planning import PlanningService


@pytest.fixture(params=["memory", "sqlite"])
def store(request, tmp_path):
    repository = InMemoryStore() if request.param == "memory" else SQLiteStore(str(tmp_path / "m2-m3.db"))
    yield repository
    if isinstance(repository, SQLiteStore):
        repository.close()


def one_meal(day, item_id="meal", quantity=200, ingredient="oats"):
    return [PlanItem(item_id, day, "breakfast", "燕麦粥", ingredient, quantity, "g", ingredient_name="燕麦")]


def test_plan_conflict_requires_a_per_meal_choice_to_replace(store):
    service = PlanningService(store)
    day = (date.today() + timedelta(days=1)).isoformat()
    first = service.preview("u", start_date=day, days=1, servings=1, items=one_meal(day, "first"))
    service.confirm(first.plan_id)
    second = service.preview("u", start_date=day, days=1, servings=1, items=one_meal(day, "second"))

    conflict = service.conflicts(second.plan_id)[0]
    assert conflict["current_name"] == "燕麦粥"
    saved = service.confirm(second.plan_id, slot_decisions={"second": "replace"})

    assert saved.status == "confirmed"
    references = store.list_active_meal_slots("u")
    assert len(references) == 2
    assert references[0].effective_to is not None
    assert references[1].effective_to is None
    assert references[1].plan_id == second.plan_id


def test_alternative_plan_stays_inactive_until_explicit_activation(store):
    service = PlanningService(store)
    day = (date.today() + timedelta(days=3)).isoformat()
    alternative = service.preview("u", start_date=day, days=1, servings=1,
                                  items=one_meal(day), alternative=True)
    service.confirm(alternative.plan_id)

    assert store.list_active_meal_slots("u") == []
    assert store.get_plan(alternative.plan_id).alternative is True
    active = service.activate_alternative(alternative.plan_id, slot_decisions={})

    assert active.alternative is False
    assert store.list_active_meal_slots("u")[0].plan_id == alternative.plan_id


def test_conflicting_alternative_can_be_saved_before_deciding_replacement(store):
    service = PlanningService(store)
    day = (date.today() + timedelta(days=3)).isoformat()
    current = service.preview("u", start_date=day, days=1, servings=1, items=one_meal(day))
    service.confirm(current.plan_id)
    alternative = service.preview("u", start_date=day, days=1, servings=1,
                                  items=one_meal(day), alternative=True)

    saved = service.confirm(alternative.plan_id)

    assert saved.alternative is True
    assert store.list_active_meal_slots("u")[0].plan_id == current.plan_id
    conflict = service.conflicts(alternative.plan_id)[0]
    service.activate_alternative(alternative.plan_id, slot_decisions={conflict["item_id"]: "replace"})
    assert store.list_active_meal_slots("u")[-1].plan_id == alternative.plan_id


def test_inventory_batches_use_expiry_and_unknown_quantity_is_not_zero(store):
    service = PlanningService(store)
    day = (date.today() + timedelta(days=2)).isoformat()
    plan = service.preview("u", start_date=day, days=1, servings=1, items=one_meal(day))
    service.confirm(plan.plan_id)
    shopping = service.generate_shopping_list(plan.plan_id)
    service.inventory_upsert(InventoryItem("expired", "u", "oats", "燕麦", 100, "g", expires_on=(date.today() + timedelta(days=1)).isoformat()))
    service.inventory_upsert(InventoryItem("usable", "u", "oats", "燕麦", 50, "g", expires_on=day))
    assert service.inventory_diff(shopping.list_id)[0].needed == 150

    service.inventory_upsert(InventoryItem("unknown", "u", "oats", "燕麦", None, "g", expires_on=day, quantity_band="unknown"))
    diff = service.inventory_diff(shopping.list_id)[0]
    assert diff.needed is None
    assert diff.gap_status == "unknown"


def test_hard_constraint_change_marks_future_active_slots_for_recheck(store):
    today = date.today()
    future = (today + timedelta(days=1)).isoformat()
    past = (today - timedelta(days=1)).isoformat()
    store.put_profile(Profile("u", version=1))
    store.save_active_meal_slot(ActiveMealSlotRef("future", "u", future, "breakfast", "p", 1, "a", "2026-01-01T00:00:00+00:00"))
    store.save_active_meal_slot(ActiveMealSlotRef("past", "u", past, "lunch", "p", 1, "b", "2026-01-01T00:00:00+00:00"))
    updated = Profile("u", allergies=["花生"], version=2, created_at="2026-01-01T00:00:00+00:00", updated_at="2026-01-02T00:00:00+00:00")

    store.put_profile_version(updated, 1, "task", "operation")

    references = {ref.reference_id: ref for ref in store.list_active_meal_slots("u")}
    assert references["future"].eligibility_status == "needs_recheck"
    assert references["past"].eligibility_status == "eligible"


def test_sqlite_migration_backfills_active_slots_from_confirmed_legacy_plans(tmp_path):
    path = tmp_path / "legacy-plans.db"
    raw = sqlite3.connect(path)
    raw.execute("CREATE TABLE schema_migrations (version TEXT PRIMARY KEY, applied_at TEXT NOT NULL)")
    for migration in sorted((Path(__file__).parents[1] / "backend/dietlens_mvp/migrations").glob("00[1-6]_*.sql")):
        raw.executescript(migration.read_text(encoding="utf-8"))
        raw.execute("INSERT OR IGNORE INTO schema_migrations VALUES (?, '2026-01-01T00:00:00+00:00')", (migration.stem,))
    day = (date.today() + timedelta(days=1)).isoformat()
    plan = Plan("legacy", "u", day, 1, 1, 1, "confirmed", one_meal(day))
    raw.execute("INSERT INTO plans(plan_id,user_id,version,status,payload,created_at,updated_at) VALUES (?,?,?,?,?,?,?)",
                (plan.plan_id, plan.user_id, plan.version, plan.status, json.dumps(plan.__dict__ | {"items": [item.__dict__ for item in plan.items]}), plan.created_at, plan.updated_at))
    raw.commit()
    raw.close()

    upgraded = SQLiteStore(str(path))
    references = upgraded.list_active_meal_slots("u")
    assert len(references) == 1
    assert references[0].plan_id == "legacy"
    upgraded.close()
