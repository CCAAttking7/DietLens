"""Targeted unit tests for Part III design refinements (GAP-01..GAP-10, ADR-02, R08)."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import time

import pytest

from dietlens_mvp import DietLensAgent, Harness, InMemoryStore, SQLiteStore
from dietlens_mvp.comprehensive_review import ComprehensiveReviewService
from dietlens_mvp.config import Settings
from dietlens_mvp.errors import ToolError
from dietlens_mvp.food import assess_menu_option
from dietlens_mvp.meal_records import MealRecordService
from dietlens_mvp.model_provider import ModelResponse
from dietlens_mvp.models import Decision, Execution, InventoryItem, PlanItem
from dietlens_mvp.planning import PlanningService, unplanned_slots
from dietlens_mvp.portability import DataPortabilityService
from dietlens_mvp.registry import ToolRegistry, ToolSpec
from dietlens_mvp.tools import filter_options, generate_actions


@pytest.fixture(params=["memory", "sqlite"])
def repo(request, tmp_path):
    store = InMemoryStore() if request.param == "memory" else SQLiteStore(str(tmp_path / "part3.db"))
    yield store
    if isinstance(store, SQLiteStore):
        store.close()


def test_gap01_atomic_plan_confirm_rolls_back_on_task_failure(repo, monkeypatch):
    harness = Harness(repo)
    agent = DietLensAgent(harness)
    agent.onboard("u1", budget=30, allergies=[], consents={"review_history": True})
    planning = PlanningService(repo)
    plan = planning.preview(
        "u1",
        start_date="2026-11-10",
        days=1,
        servings=1,
        items=[PlanItem("l", "2026-11-10", "午餐", "番茄面", "tomato", 150, "g")],
    )
    task = harness.create_task("u1", "plan")
    plan.task_id = task.task_id
    repo.save_plan(plan)
    harness.plan_previewed(task.task_id, plan.plan_id)

    def boom(*args, **kwargs):
        raise ToolError("injected_task_failure")

    monkeypatch.setattr(harness, "plan_confirmed", boom)
    with pytest.raises(ToolError, match="injected_task_failure"):
        harness.confirm_plan_atomic(planning, plan.plan_id, operation_key="op-plan-atomic")

    # Both plan and task remain unconfirmed (zero split writes).
    assert repo.get_plan(plan.plan_id).status == "draft"
    assert repo.get_task(task.task_id).state.value == "created"
    assert repo.get_receipt("op-plan-atomic") is None


def test_gap01_atomic_quick_log_confirm_rolls_back_and_replays(repo, monkeypatch):
    harness = Harness(repo)
    agent = DietLensAgent(harness)
    agent.onboard("u1", budget=30, allergies=[], consents={"review_history": True})
    records = MealRecordService(repo)
    draft = records.preview("u1", meal_date="2026-11-10", meal_slot="午餐", name="番茄面")
    task = harness.create_task("u1", "quick_log")
    harness.quick_log_preview(task.task_id, {
        "record_id": draft.record_id, "user_id": "u1", "meal_date": "2026-11-10", "meal_slot": "午餐",
        "name": "番茄面", "ingredient_id": "", "quantity": None, "unit": None, "eaten_at": None,
        "source": "user_self_report", "plan_id": None, "plan_item_id": None,
    })

    real_confirm = harness.quick_log_confirmed
    monkeypatch.setattr(harness, "quick_log_confirmed", lambda *a, **kw: (_ for _ in ()).throw(ToolError("injected_fail")))
    with pytest.raises(ToolError, match="injected_fail"):
        harness.confirm_quick_log_atomic(records, task.task_id, draft, operation_key="ql-atomic-1")

    assert records.list("u1") == []
    assert repo.get_task(task.task_id).state.value == "created"

    monkeypatch.setattr(harness, "quick_log_confirmed", real_confirm)
    t1, r1 = harness.confirm_quick_log_atomic(records, task.task_id, draft, operation_key="ql-atomic-1")
    t2, r2 = harness.confirm_quick_log_atomic(records, task.task_id, draft, operation_key="ql-atomic-1")
    assert t1.state.value == "done"
    assert r1.record_id == r2.record_id
    assert len(records.list("u1")) == 1


def test_gap10_concurrent_harness_invocations_do_not_leak_users(tmp_path):
    store = SQLiteStore(str(tmp_path / "concurrent.db"))
    try:
        harness = Harness(store)
        agent = DietLensAgent(harness)
        agent.onboard("alice", budget=25, allergies=["花生"], consents={"review_history": True})
        agent.onboard("bob", budget=50, allergies=["牛奶"], consents={"review_history": True})

        def run_user(uid: str, meal: str, option: str):
            task = harness.create_task(uid, "micro_action")
            task = harness.context(task.task_id, meal, [option])
            assert task.context.user_id == uid
            return uid, task.context.user_id, task.context.allergies

        with ThreadPoolExecutor(max_workers=4) as pool:
            futs = [
                pool.submit(run_user, "alice" if i % 2 == 0 else "bob", "午餐", "番茄面" if i % 2 == 0 else "鸡肉饭")
                for i in range(16)
            ]
            results = [f.result() for f in futs]

        for expected_uid, actual_uid, allergies in results:
            assert expected_uid == actual_uid
            assert allergies == (["花生"] if expected_uid == "alice" else ["牛奶"])
    finally:
        store.close()


def test_adr02_hosted_postgres_mode_fails_visibly_without_sqlite_fallback(tmp_path):
    settings = Settings(
        database_path=str(tmp_path / "should_not_exist.db"),
        supabase_db_url="postgresql://invalid:invalid@127.0.0.1:1/nonexistent?connect_timeout=1",
        auth_mode="supabase",
    )
    with pytest.raises(ToolError, match="cloud_storage_unavailable"):
        settings.create_store("postgres")
    with pytest.raises(ToolError, match="cloud_storage_unavailable"):
        settings.create_store("auto")
    assert not (tmp_path / "should_not_exist.db").exists()


def test_gap02_evidence_gated_hidden_ingredients_and_addon_conflict(repo):
    harness = Harness(repo)
    agent = DietLensAgent(harness)
    agent.onboard("u1", budget=30, allergies=["花生", "水果"], consents={"review_history": True})

    # Dish name looks safe, but hidden sauce contains peanut -> blocked.
    hidden = assess_menu_option("番茄拌面", ["花生"], ingredients=["面条", "番茄", "花生酱"], allergens=["花生"])
    assert hidden.status == "blocked"

    # Unknown ingredients with allergy present -> needs_confirmation, never safe.
    unknown = assess_menu_option("番茄拌面", ["花生"], ingredients=None, allergens=None)
    assert unknown.status == "needs_confirmation"

    # Verified safe dish passes, and add-on fruit suggestion is skipped due to fruit allergy.
    task = harness.create_task("u1", "micro_action")
    task = harness.context(
        task.task_id,
        "午餐",
        ["番茄拌面", "清炒时蔬饭"],
        option_evidence={
            "番茄拌面": {"ingredients": ["面条", "番茄", "花生酱"], "allergens": ["花生"]},
            "清炒时蔬饭": {"ingredients": ["米饭", "青菜"], "allergens": []},
        },
        evidence_required=True,
    )
    assert len(task.candidates) == 1
    assert "清炒时蔬饭" in task.candidates[0].behavior
    assert "水果" not in task.candidates[0].behavior


def test_r08_delete_user_data_removes_all_receipts_and_derived_artifacts(repo):
    harness = Harness(repo)
    agent = DietLensAgent(harness)
    agent.onboard("u1", budget=30, allergies=[], consents={"review_history": True})
    task = agent.begin("u1", "午餐", ["鸡肉饭"], operation_key="start-u1")
    harness.decide(task.task_id, Decision.ADOPT, operation_key="dec-u1")
    harness.feedback(task.task_id, Execution.COMPLETE, operation_key="fb-u1")
    agent.review(task.task_id)

    plans = PlanningService(repo)
    plan = plans.preview("u1", start_date="2026-11-10", days=1, servings=1, items=[PlanItem("l", "2026-11-10", "午餐", "鸡肉饭", "chicken", 100, "g")])
    plans.confirm(plan.plan_id)
    plans.generate_shopping_list(plan.plan_id)

    records = MealRecordService(repo)
    rec = records.confirm(records.preview("u1", meal_date="2026-11-10", meal_slot="午餐", name="鸡肉饭"))

    DataPortabilityService(repo).delete("u1", confirmed=True)
    assert repo.get_profile("u1") is None
    assert repo.get_receipt(f"{task.task_id}:command:review") is None
    assert repo.get_receipt(f"plan-confirm:{plan.plan_id}:1") is None
    assert repo.get_receipt(f"meal-record-confirm:{rec.record_id}") is None
    assert repo.get_receipt("start:u1:start-u1") is None


def test_gap09_registry_enforces_timeout_retry_whitelist_and_budget_warning(repo):
    reg = ToolRegistry()
    schema = {"type": "object", "properties": {}, "required": [], "additionalProperties": False}
    out_schema = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"], "additionalProperties": False}

    calls = {"n": 0}

    def flaky_read():
        calls["n"] += 1
        if calls["n"] == 1:
            raise ToolError("transient_read_error")
        return {"ok": True}

    reg.register(ToolSpec("flaky", "read", False, schema, out_schema, max_retries=1), flaky_read)
    assert reg.invoke("flaky", {}) == {"ok": True}
    assert reg.last_invocation["attempts"] == 2

    reg.register(ToolSpec("slow", "read", False, schema, out_schema, timeout_seconds=0.05, enforce_thread_timeout=True), lambda: (time.sleep(0.2) or {"ok": True}))
    with pytest.raises(ToolError, match="tool_timeout"):
        reg.invoke("slow", {})

    with pytest.raises(ValueError, match="write_tool_retry_forbidden"):
        reg.register(ToolSpec("bad_write", "write", True, schema, out_schema, max_retries=1), lambda: {"ok": True})

    # Budget 80% warning & missing pricing block on paid provider.
    class FakePaidProvider:
        model = "paid-model"

        def complete(self, messages, tools, schema):
            return ModelResponse(content='{"intent":"micro_action","meal":"午餐","options":["鸡肉饭"],"missing_fields":[],"user_message":"ok"}', model="paid-model")

    harness = Harness(repo, provider=FakePaidProvider(), pricing_configured=False, require_pricing_for_paid=True)
    DietLensAgent(harness).onboard("u1", budget=30, allergies=[], consents={"review_history": True})
    t = harness.create_task("u1", "micro_action")
    with pytest.raises(ToolError, match="pricing_config_missing"):
        harness.interpret(t.task_id, [{"role": "user", "content": "中午吃鸡肉饭"}])

    harness_budget = Harness(repo)
    t2 = harness_budget.create_task("u1", "micro_action")
    t2.budget_units = 2
    repo.save_task(t2)
    harness_budget.interpret(t2.task_id, [{"role": "user", "content": "中午吃鸡肉饭"}])
    events = [e.event_type for e in repo.list_events(t2.task_id)]
    assert "model.budget_warning" in events


def test_gap03_04_05_08_planning_unknown_inventory_and_multiperson_prefill(repo):
    plans = PlanningService(repo)
    records = MealRecordService(repo)

    # GAP-05: full_meals rejects incomplete day; selected_meals exposes unplanned_slots.
    item_tomato = PlanItem("l1", "2026-11-10", "午餐", "番茄鸡蛋面", "tomato", 150, "g", servings=2, quantity_basis="per_person", ingredient_name="番茄")
    item_noodle = PlanItem("l2", "2026-11-10", "午餐", "番茄鸡蛋面", "noodle", 100, "g", servings=2, quantity_basis="per_person", ingredient_name="面条")
    with pytest.raises(ToolError, match="meal_count_mismatch"):
        plans.preview("u1", start_date="2026-11-10", days=1, servings=2, items=[item_tomato], plan_mode="full_meals")

    plan = plans.preview("u1", start_date="2026-11-10", days=1, servings=2, items=[item_tomato, item_noodle], plan_mode="selected_meals", allow_multi_ingredient=True)
    assert len(unplanned_slots(plan)) == 2  # 早餐, 晚餐
    plans.confirm(plan.plan_id)

    shopping = plans.generate_shopping_list(plan.plan_id)
    plans.inventory_upsert(InventoryItem("inv-t", "u1", "tomato", "番茄", 100, "g"))
    diff = {item.ingredient_id: item for item in plans.inventory_diff(shopping.list_id)}
    # 2 people * 150g = 300g, minus 100g stock = 200g needed, inventory_status == known.
    assert diff["tomato"].quantity == 300.0
    assert diff["tomato"].needed == 200.0
    assert diff["tomato"].inventory_status == "known"
    # Noodle not registered in inventory -> inventory_status == unknown, available is None.
    assert diff["noodle"].quantity == 200.0
    assert diff["noodle"].inventory_status == "unknown"
    assert diff["noodle"].available is None

    # GAP-08: Multi-person prefill leaves personal quantity unknown (None) and sets evidence_type='user_self_report'.
    draft = records.prefill("u1", plan.plan_id, "l1")
    assert draft.quantity is None and draft.unit is None
    assert draft.source == "plan_prefill"
    assert draft.evidence_type == "user_self_report"


def test_gap06_07_srs_review_slot_dedup_and_execution_date_attribution(repo):
    harness = Harness(repo)
    agent = DietLensAgent(harness)
    agent.onboard("u1", budget=30, allergies=[], consents={"review_history": True})
    plans = PlanningService(repo)
    records = MealRecordService(repo)
    review = ComprehensiveReviewService(repo)

    p = plans.preview("u1", start_date="2026-11-02", days=1, servings=1, items=[
        PlanItem("b", "2026-11-02", "早餐", "燕麦", "oat", 50, "g"),
        PlanItem("l", "2026-11-02", "午餐", "鸡肉饭", "chicken", 1, "份"),
        PlanItem("d", "2026-11-02", "晚餐", "番茄面", "tomato", 1, "份"),
    ])
    plans.confirm(p.plan_id)
    # Two records in the same lunch slot must count as 1 covered slot, not 2/3!
    records.confirm(records.preview("u1", meal_date="2026-11-02", meal_slot="午餐", name="鸡肉饭"))
    records.confirm(records.preview("u1", meal_date="2026-11-02", meal_slot="午餐", name="无糖豆浆"))

    # Action executed on Sunday 2026-11-08, late feedback submitted on Monday 2026-11-09.
    t = agent.begin("u1", "午餐", ["鸡肉饭"])
    agent.adopt(t.task_id)
    action = repo.list_actions("u1")[0]
    action.execution_date = "2026-11-08"
    action.window_end_at = "2026-11-08T14:00:00+00:00"
    action.execution = Execution.COMPLETE
    action.feedback_history = [{"execution": "complete", "recorded_at": "2026-11-09T02:00:00+00:00", "version": 2, "note": "补报"}]
    repo.save_action(action, "seed-late-feedback")

    res = review.generate("u1", period="week", anchor_date="2026-11-04", tz_offset_hours=8.0, attribution_mode="srs_execution_date", as_of=datetime(2026, 11, 9, 3, tzinfo=timezone.utc))
    assert res["actual"]["coverage"]["numerator"] == 1
    assert res["actual"]["coverage"]["denominator"] == 3
    assert res["srs_metrics"]["north_star_completed_actions"]["value"] == 1
    assert res["srs_metrics"]["feedback_coverage_by_window"]["value"] == 1.0
