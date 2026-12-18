from datetime import date
from datetime import datetime, timezone

import pytest

from dietlens_mvp import Harness, InMemoryStore
from dietlens_mvp.comprehensive_review import ComprehensiveReviewService, resolve_period
from dietlens_mvp.errors import ToolError
from dietlens_mvp.meal_records import MealRecordService
from dietlens_mvp.models import MealRecord, PlanItem
from dietlens_mvp.models import Execution
from dietlens_mvp.planning import PlanningService


def setup_user():
    store = InMemoryStore()
    from dietlens_mvp import DietLensAgent, Harness
    agent = DietLensAgent(Harness(store))
    agent.onboard("u", budget=30, allergies=[], consents={"review_history": True})
    return store, PlanningService(store), MealRecordService(store), ComprehensiveReviewService(store)


def test_period_boundaries():
    assert resolve_period("day", "2026-11-04") == (date(2026, 11, 4), date(2026, 11, 4))
    assert resolve_period("week", "2026-11-04") == (date(2026, 11, 2), date(2026, 11, 8))
    assert resolve_period("month", "2026-11-04") == (date(2026, 11, 1), date(2026, 11, 30))
    with pytest.raises(ToolError, match="invalid_review_period"):
        resolve_period("quarter", "2026-11-04")


def test_review_keeps_plan_actual_and_unknown_separate():
    store, plans, records, review = setup_user()
    items = [PlanItem("b", "2026-11-04", "早餐", "燕麦", "oat", 50, "g"),
             PlanItem("l", "2026-11-04", "午餐", "鸡肉饭", "chicken", 1, "份"),
             PlanItem("d", "2026-11-04", "晚餐", "番茄面", "tomato", 1, "份")]
    plan = plans.preview("u", start_date="2026-11-04", days=1, servings=1, items=items)
    plans.confirm(plan.plan_id)
    saved = records.confirm(records.preview(user_id="u", meal_date="2026-11-04", meal_slot="午餐", name="鸡肉饭"))
    result = review.generate("u", period="day", anchor_date="2026-11-04")
    assert result["plan"]["planned_meals"] == 3
    assert result["actual"]["recorded_meals"] == 1
    assert result["actual"]["coverage"]["value"] is None
    assert result["actual"]["coverage"]["status"] == "unknown"
    assert result["actual"]["plan_record_count"] == {"recorded_meals": 1, "planned_meals": 3}
    assert result["nutrition"]["coverage"]["value"] is None
    assert result["nutrition"]["coverage"]["status"] == "unknown"
    assert result["nutrition"]["unknown"] == 1
    assert result["actual"]["records"][0]["record_id"] == saved.record_id
    assert len(result["timeline"]) == 3
    assert sum(item["status"] == "same_slot" for item in result["timeline"]) == 1
    assert sum(item["status"] == "planned" for item in result["timeline"]) == 2
    assert result["source"] == "deterministic_template"


def test_zero_denominator_is_not_zero_ratio_and_consent_is_required():
    store, _, _, review = setup_user()
    result = review.generate("u", period="day", anchor_date="2026-11-04")
    assert result["actual"]["coverage"]["value"] is None
    assert result["nutrition"]["coverage"]["value"] is None
    store.profiles["u"].consents["review_history"] = False
    with pytest.raises(ToolError, match="review_consent_required"):
        review.generate("u", period="day", anchor_date="2026-11-04")


def test_frozen_period_does_not_count_later_feedback():
    store, _, _, review = setup_user()
    from dietlens_mvp import DietLensAgent
    agent = DietLensAgent(Harness(store))
    task = agent.begin("u", "午餐", ["鸡肉饭"])
    agent.adopt(task.task_id)
    action = store.list_actions("u")[0]
    action.created_at = datetime(2026, 11, 4, 9, tzinfo=timezone.utc)
    action.execution = Execution.COMPLETE
    action.feedback_history = [{"execution": "complete", "recorded_at": "2026-11-05T09:00:00+00:00", "version": 2, "note": ""}]
    store.actions[action.action_id] = action
    result = review.generate("u", period="day", anchor_date="2026-11-04")
    assert result["actions"]["completed"] == 0
    assert result["actions"]["feedback_received"] == 0


def test_review_emits_explanatory_insights_for_plan_gap_and_unknown_quantity():
    store, plans, records, review = setup_user()
    items = [PlanItem("b", "2026-11-04", "早餐", "燕麦", "oat", 50, "g"),
             PlanItem("l", "2026-11-04", "午餐", "鸡肉饭", "chicken", 1, "份")]
    plan = plans.preview("u", start_date="2026-11-04", days=1, servings=1, items=items)
    plans.confirm(plan.plan_id)
    records.confirm(records.preview(user_id="u", meal_date="2026-11-04", meal_slot="午餐", name="临时的一餐"))
    result = review.generate("u", period="day", anchor_date="2026-11-04")
    kinds = {item["kind"] for item in result["insights"]}
    assert "plan_gap" in kinds
    assert "unknown_quantity" in kinds
    assert all(item["body"] and item["evidence"] for item in result["insights"])



def test_at09_feedback_window_metrics_and_performed_week_north_star():
    store, _, _, review = setup_user()
    from dietlens_mvp import DietLensAgent
    agent = DietLensAgent(Harness(store))
    outcomes = ["complete", "complete", "partial", "not_done", "unknown"]
    for index, outcome in enumerate(outcomes):
        task = agent.begin("u", "??", [f"????{index}"])
        agent.adopt(task.task_id)
        action = store.list_actions("u")[-1]
        action.decision_at = datetime(2026, 12, 7, 10, tzinfo=timezone.utc)
        action.feedback_window_ends_at = datetime(2026, 12, 8, 10, tzinfo=timezone.utc)
        action.execution = Execution(outcome)
        action.feedback_history = [{
            "execution": outcome,
            "performed_at": "2026-12-09" if outcome == "complete" else None,
            "note": "",
            "version": 2,
            "recorded_at": "2026-12-08T09:00:00+00:00",
        }]
        store.actions[action.action_id] = action

    result = review.generate("u", period="week", anchor_date="2026-12-10")

    assert result["actions"]["closed_adoptions"] == 5
    assert result["actions"]["feedback_received"] == 4
    assert result["actions"]["completed"] == 2
    assert result["actions"]["feedback_coverage"]["value"] == 0.8
    assert result["actions"]["completion_among_feedback"]["value"] == 0.5
    assert result["north_star"]["value"] == 2
    assert result["north_star"]["period_basis"] == "performed_at"
    assert result["period"]["timezone"] == "Asia/Shanghai"


def test_late_correction_updates_performed_week_but_keeps_feedback_window_frozen():
    store, _, _, review = setup_user()
    from dietlens_mvp import DietLensAgent
    agent = DietLensAgent(Harness(store))
    task = agent.begin("u", "??", ["???"])
    agent.adopt(task.task_id)
    action = store.list_actions("u")[0]
    action.decision_at = datetime(2026, 12, 7, 10, tzinfo=timezone.utc)
    action.feedback_window_ends_at = datetime(2026, 12, 8, 10, tzinfo=timezone.utc)
    action.execution = Execution.PARTIAL
    action.feedback_history = [{
        "execution": "partial", "performed_at": "2026-12-09", "note": "",
        "version": 2, "recorded_at": "2026-12-08T09:00:00+00:00",
    }]
    store.actions[action.action_id] = action
    agent.report(task.task_id, Execution.PARTIAL, performed_at="2026-12-09")
    current = store.get_task(task.task_id)
    agent.correct_report(task.task_id, Execution.COMPLETE, performed_at="2026-12-09",
                         operation_key="late-correction", expected_version=current.version)

    result = review.generate("u", period="week", anchor_date="2026-12-10")

    assert result["north_star"]["value"] == 1
    assert result["actions"]["feedback_coverage"]["value"] == 1.0
    assert result["actions"]["completion_among_feedback"]["value"] == 0.0



def test_candidate_switch_is_recorded_as_an_explicit_review_event():
    store, _, _, review = setup_user()
    from dietlens_mvp import DietLensAgent
    agent = DietLensAgent(Harness(store))
    task = agent.begin("u", "lunch", ["chicken rice", "tomato noodles"])
    agent.adopt(task.task_id, action_index=1)

    result = review.generate("u", period="week")

    changes = result["actions"]["candidate_changes"]
    assert changes["switched"] == 1
    assert changes["modified"] == 0
    assert len(changes["source_event_ids"]) == 1


def test_review_excludes_replaced_and_alternative_plans():
    store, plans, _, review = setup_user()
    first = plans.preview("u", start_date="2026-11-04", days=1, servings=1, items=[
        PlanItem("b1", "2026-11-04", "breakfast", "燕麦粥", "oat", 1, "份"),
        PlanItem("l1", "2026-11-04", "lunch", "鸡肉饭", "chicken", 1, "份"),
    ])
    plans.confirm(first.plan_id)

    replacement = plans.preview("u", start_date="2026-11-04", days=1, servings=1, items=[
        PlanItem("b2", "2026-11-04", "breakfast", "牛奶面包", "bread", 1, "份"),
        PlanItem("l2", "2026-11-04", "lunch", "香煎鸡胸沙拉", "salad", 1, "份"),
    ])
    conflicts = plans.conflicts(replacement.plan_id)
    assert len(conflicts) == 2
    plans.confirm(replacement.plan_id, slot_decisions={"b2": "keep", "l2": "replace"})

    alternative = plans.preview("u", start_date="2026-11-04", days=1, servings=1, items=[
        PlanItem("d_alt", "2026-11-04", "dinner", "牛肉面", "beef", 1, "份"),
    ], alternative=True)
    plans.confirm(alternative.plan_id)

    result = review.generate("u", period="day", anchor_date="2026-11-04")
    assert result["plan"]["planned_meals"] == 2
    assert [item["name"] for item in result["plan"]["items"]] == ["燕麦粥", "香煎鸡胸沙拉"]
    assert [entry["slot"] for entry in result["timeline"]] == ["早餐", "午餐"]
    assert [entry["planned"][0]["name"] for entry in result["timeline"]] == ["燕麦粥", "香煎鸡胸沙拉"]
    assert alternative.plan_id not in result["links"]["plan_ids"]

    plans.activate_alternative(alternative.plan_id, slot_decisions={})
    after_activate = review.generate("u", period="day", anchor_date="2026-11-04")
    assert after_activate["plan"]["planned_meals"] == 3
    assert [entry["slot"] for entry in after_activate["timeline"]] == ["早餐", "午餐", "晚餐"]
    assert alternative.plan_id in after_activate["links"]["plan_ids"]


def test_review_and_plan_unify_english_and_chinese_meal_slots(tmp_path):
    from dietlens_mvp import DietLensAgent, SQLiteStore
    store = SQLiteStore(str(tmp_path / "slots.db"))
    try:
        agent = DietLensAgent(Harness(store))
        agent.onboard("u", budget=30, allergies=[], consents={"review_history": True})
        plans = PlanningService(store)
        records = MealRecordService(store)
        review = ComprehensiveReviewService(store)

        with pytest.raises(ToolError, match="duplicate_plan_meal"):
            plans.preview("u", start_date="2026-11-04", days=1, servings=1, items=[
                PlanItem("l1", "2026-11-04", "lunch", "鸡肉饭", "chicken", 1, "份"),
                PlanItem("l2", "2026-11-04", "午餐", "番茄面", "tomato", 1, "份"),
            ])

        first = plans.preview("u", start_date="2026-11-04", days=1, servings=1, items=[
            PlanItem("d1", "2026-11-04", "dinner", "番茄面", "tomato", 1, "份"),
            PlanItem("b1", "2026-11-04", "breakfast", "燕麦", "oat", 1, "份"),
            PlanItem("l1", "2026-11-04", "午餐", "鸡肉饭", "chicken", 1, "份"),
        ])
        plans.confirm(first.plan_id)

        second = plans.preview("u", start_date="2026-11-04", days=1, servings=1, items=[
            PlanItem("l2", "2026-11-04", "lunch", "香煎鸡胸沙拉", "salad", 1, "份"),
        ])
        conflicts = plans.conflicts(second.plan_id)
        assert len(conflicts) == 1 and conflicts[0]["current_name"] == "鸡肉饭"
        plans.confirm(second.plan_id, slot_decisions={"l2": "replace"})

        # One meal logged in Chinese (e.g. from CareScreen) and one in English (e.g. from MealJournal)
        records.confirm(records.preview(user_id="u", meal_date="2026-11-04", meal_slot="午餐", name="香煎鸡胸沙拉"))
        records.confirm(records.preview(user_id="u", meal_date="2026-11-04", meal_slot="lunch", name="加份酸奶"))

        result = review.generate("u", period="day", anchor_date="2026-11-04")
        assert result["plan"]["planned_meals"] == 3
        assert [entry["slot"] for entry in result["timeline"]] == ["早餐", "午餐", "晚餐"]
        lunch_row = result["timeline"][1]
        assert [item["name"] for item in lunch_row["planned"]] == ["香煎鸡胸沙拉"]
        assert [item["name"] for item in lunch_row["recorded"]] == ["香煎鸡胸沙拉", "加份酸奶"]
        assert lunch_row["status"] == "same_slot"
    finally:
        store.close()
