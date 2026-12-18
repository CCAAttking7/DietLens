"""Regression tests locking in all defects exposed and fixed during PoC-A, PoC-B, and PoC-C."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
import time

import pytest

from dietlens_mvp import DietLensAgent, Harness, InMemoryStore, SQLiteStore
from dietlens_mvp.errors import ToolError
from dietlens_mvp.meal_records import MealRecordService
from dietlens_mvp.models import Context, Decision, Execution, PlanItem
from dietlens_mvp.planning import PlanningService
from dietlens_mvp.portability import DataPortabilityService
from dietlens_mvp.tools import filter_options, generate_actions


@pytest.fixture(params=["memory", "sqlite"])
def store(request, tmp_path):
    repo = InMemoryStore() if request.param == "memory" else SQLiteStore(str(tmp_path / "poc_reg.db"))
    yield repo
    if isinstance(repo, SQLiteStore):
        repo.close()


def test_poc_a_micro_action_normalizes_cn_en_allergens_and_avoids_conflicting_addons():
    ctx_alias = Context("u", "午餐", ["Peanut salad", "清蒸鱼"], 30.0, ["花生"], [], profile_version=1, allergies_confirmed=True)
    assert filter_options(ctx_alias) == ["清蒸鱼"]

    ctx_fruit = Context("u", "午餐", ["鸡肉饭"], 30.0, ["水果"], [], profile_version=1, allergies_confirmed=True)
    first = generate_actions(ctx_fruit, ["鸡肉饭"])
    second = generate_actions(ctx_fruit, ["鸡肉饭"], prior_actions=first)
    assert all("水果" not in act.behavior for act in second)


def test_poc_b_same_operation_key_conflicting_slot_decisions_rejected(store):
    planning = PlanningService(store)
    d = (date.today() + timedelta(days=2)).isoformat()
    p1 = planning.preview("u", start_date=d, days=1, servings=1, items=[PlanItem("a", d, "午餐", "鸡肉饭", "c", 100, "g")])
    planning.confirm(p1.plan_id)
    p2 = planning.preview("u", start_date=d, days=1, servings=1, items=[PlanItem("b", d, "午餐", "牛肉面", "b", 100, "g")])
    planning.confirm(p2.plan_id, operation_key="op-b-1", slot_decisions={"b": "replace"})
    with pytest.raises(ToolError, match="operation_conflict"):
        planning.confirm(p2.plan_id, operation_key="op-b-1", slot_decisions={"b": "keep"})


def test_poc_b_atomic_plan_confirm_rolls_back_on_task_failure(store, monkeypatch):
    harness = Harness(store)
    DietLensAgent(harness).onboard("u", budget=30, allergies=[], consents={"review_history": True})
    planning = PlanningService(store)
    d = (date.today() + timedelta(days=3)).isoformat()
    plan = planning.preview("u", start_date=d, days=1, servings=1, items=[PlanItem("l", d, "午餐", "番茄面", "t", 150, "g")])
    task = harness.create_task("u", "plan")
    plan.task_id = task.task_id
    store.save_plan(plan)
    harness.plan_previewed(task.task_id, plan.plan_id)

    monkeypatch.setattr(harness, "plan_confirmed", lambda *a, **kw: (_ for _ in ()).throw(ToolError("boom")))
    with pytest.raises(ToolError, match="boom"):
        harness.confirm_plan_atomic(planning, plan.plan_id, operation_key="op-atomic-plan")
    assert store.get_plan(plan.plan_id).status == "draft"
    assert store.get_task(task.task_id).state.value == "created"


def test_poc_c_atomic_quick_log_rolls_back_and_replays_idempotently(store, monkeypatch):
    harness = Harness(store)
    DietLensAgent(harness).onboard("u", budget=30, allergies=[], consents={"review_history": True})
    records = MealRecordService(store)
    draft = records.preview("u", meal_date="2026-12-13", meal_slot="午餐", name="清蒸鱼")
    task = harness.create_task("u", "quick_log")
    harness.quick_log_preview(task.task_id, {
        "record_id": draft.record_id, "user_id": "u", "meal_date": "2026-12-13", "meal_slot": "午餐",
        "name": "清蒸鱼", "ingredient_id": "", "quantity": None, "unit": None, "eaten_at": None,
        "source": "user_self_report", "plan_id": None, "plan_item_id": None,
    })
    orig = harness.quick_log_confirmed
    monkeypatch.setattr(harness, "quick_log_confirmed", lambda *a, **kw: (_ for _ in ()).throw(ToolError("boom")))
    with pytest.raises(ToolError, match="boom"):
        harness.confirm_quick_log_atomic(records, task.task_id, draft, operation_key="ql-op-1")
    assert records.list("u") == []
    assert store.get_task(task.task_id).state.value == "created"

    monkeypatch.setattr(harness, "quick_log_confirmed", orig)
    t1, r1 = harness.confirm_quick_log_atomic(records, task.task_id, draft, operation_key="ql-op-1")
    t2, r2 = harness.confirm_quick_log_atomic(records, task.task_id, draft, operation_key="ql-op-1")
    assert t1.state.value == "done" and r1.record_id == r2.record_id and len(records.list("u")) == 1


def test_poc_c_deletion_cleans_derived_review_and_record_receipts(store):
    harness = Harness(store)
    agent = DietLensAgent(harness)
    agent.onboard("u", budget=30, allergies=[], consents={"review_history": True})
    tk = agent.begin("u", "午餐", ["鸡肉饭"])
    harness.decide(tk.task_id, Decision.ADOPT)
    harness.feedback(tk.task_id, Execution.COMPLETE)
    agent.review(tk.task_id)
    records = MealRecordService(store)
    records.confirm(records.preview("u", meal_date="2026-12-13", meal_slot="午餐", name="鸡肉饭"), operation_key="rec-del-key")

    assert store.get_receipt(f"{tk.task_id}:command:review") is not None
    assert store.get_receipt("rec-del-key") is not None
    DataPortabilityService(store).delete("u", confirmed=True)
    assert store.get_receipt(f"{tk.task_id}:command:review") is None
    assert store.get_receipt("rec-del-key") is None


def test_poc_c_harness_context_var_isolates_concurrent_users(tmp_path):
    repo = SQLiteStore(str(tmp_path / "iso.db"))
    try:
        harness = Harness(repo)
        agent = DietLensAgent(harness)
        agent.onboard("alice", budget=30, allergies=["花生"], consents={"review_history": True})
        agent.onboard("bob", budget=40, allergies=["牛奶"], consents={"review_history": True})

        def run_one(i: int):
            uid = "alice" if i % 2 == 0 else "bob"
            tk = harness.create_task(uid, "micro_action")
            tk = harness.context(tk.task_id, "午餐", ["番茄面"])
            return tk.context.user_id == uid and tk.context.allergies == (["花生"] if uid == "alice" else ["牛奶"])

        with ThreadPoolExecutor(max_workers=4) as pool:
            assert all(pool.map(run_one, range(12)))
    finally:
        repo.close()
