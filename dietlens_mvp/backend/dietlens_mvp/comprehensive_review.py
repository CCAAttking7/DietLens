"""Bounded, deterministic review for the product workbench."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .errors import ToolError
from .models import Decision, Execution
from .planning import canonical_meal_slot
from .tools import FEEDBACK_WINDOW


def _ratio(numerator: int, denominator: int) -> dict:
    return {"numerator": numerator, "denominator": denominator,
            "value": (numerator / denominator if denominator else None),
            "status": "ok" if denominator else "not_applicable"}


REVIEW_TIMEZONE = ZoneInfo("Asia/Shanghai")

def _timestamp(value: str | datetime | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = value if isinstance(value, datetime) else datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed


def _local_date(value: datetime | None) -> date | None:
    return value.astimezone(REVIEW_TIMEZONE).date() if value else None


def _latest_feedback(action):
    if not action.feedback_history:
        return None
    history = [(_timestamp(item.get("recorded_at")), item) for item in action.feedback_history]
    history = [(recorded_at, item) for recorded_at, item in history if recorded_at]
    return max(history, key=lambda entry: entry[0])[1] if history else None


def _feedback_at_deadline(action):
    deadline = action.feedback_window_ends_at
    if deadline is None:
        return None
    history = []
    for item in action.feedback_history:
        recorded_at = _timestamp(item.get("recorded_at"))
        if recorded_at and recorded_at <= deadline:
            history.append((recorded_at, item))
    return max(history, key=lambda entry: entry[0])[1] if history else None


def _decision_date(action) -> date | None:
    return _local_date(action.decision_at or action.created_at)


def _feedback_window_date(action) -> date | None:
    return _local_date(action.feedback_window_ends_at)


def _performed_date(feedback) -> date | None:
    if not feedback:
        return None
    try:
        return date.fromisoformat(feedback.get("performed_at") or "")
    except ValueError:
        return None


def resolve_period(period: str = "week", anchor_date: str | None = None) -> tuple[date, date]:
    anchor = date.fromisoformat(anchor_date) if anchor_date else datetime.now(REVIEW_TIMEZONE).date()
    if period == "day":
        return anchor, anchor
    if period == "month":
        start = anchor.replace(day=1)
        next_month = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
        return start, next_month - timedelta(days=1)
    if period == "week":
        start = anchor - timedelta(days=anchor.weekday())
        return start, start + timedelta(days=6)
    raise ToolError("invalid_review_period")


class ComprehensiveReviewService:
    def __init__(self, store):
        self.store = store

    def generate(self, user_id: str, *, period: str = "week", anchor_date: str | None = None) -> dict:
        profile = self.store.get_profile(user_id)
        if profile is None or not profile.consents.get("review_history", False):
            raise ToolError("review_consent_required")
        start, end = resolve_period(period, anchor_date)

        slot_order = {"早餐": 0, "早午餐": 1, "午餐": 2, "下午茶": 3, "晚餐": 4, "夜宵": 5}
        plans_by_id = {plan.plan_id: plan for plan in self.store.list_plans(user_id)
                       if plan.status == "confirmed" and not plan.alternative}
        active_refs = [ref for ref in self.store.list_active_meal_slots(user_id)
                       if ref.effective_to is None and start <= date.fromisoformat(ref.meal_date) <= end]
        planned_entries = []
        for ref in active_refs:
            plan = plans_by_id.get(ref.plan_id)
            item = next((entry for entry in plan.items if entry.item_id == ref.plan_item_id), None) if plan else None
            if item is not None:
                planned_entries.append((plan.plan_id, item))
        planned_entries.sort(key=lambda pair: (pair[1].meal_date, slot_order.get(canonical_meal_slot(pair[1].meal_slot), 99), pair[1].item_id))
        planned_items = [item for _, item in planned_entries]
        records = [record for record in self.store.list_meal_records(user_id)
                   if start <= date.fromisoformat(record.meal_date) <= end]
        all_actions = self.store.list_actions(user_id)
        adopted_actions = {action.action_id: action for action in all_actions
                           if action.decision == Decision.ADOPT}
        decision_actions = [action for action in adopted_actions.values()
                            if _decision_date(action) and start <= _decision_date(action) <= end]
        now = datetime.now(timezone.utc)
        window_actions = [action for action in adopted_actions.values()
                          if action.feedback_window_ends_at is not None
                          and action.feedback_window_ends_at <= now
                          and _feedback_window_date(action)
                          and start <= _feedback_window_date(action) <= end]
        deadline_feedback = {action.action_id: _feedback_at_deadline(action) for action in window_actions}
        valid_feedback = [action for action in window_actions
                          if (deadline_feedback[action.action_id] or {}).get("execution")
                          in {Execution.COMPLETE.value, Execution.PARTIAL.value, Execution.NOT_DONE.value}]
        completed_feedback = [action for action in valid_feedback
                              if deadline_feedback[action.action_id].get("execution") == Execution.COMPLETE.value]
        latest_feedback = {action.action_id: _latest_feedback(action) for action in adopted_actions.values()}
        candidate_change_events = {}
        for action in decision_actions:
            if not action.task_id:
                continue
            for event in self.store.list_events(action.task_id):
                event_date = _local_date(event.timestamp)
                if event.event_type != "candidate.switched" or not event_date or not start <= event_date <= end:
                    continue
                event_id = f"{event.task_id}:{event.operation_key or event.timestamp.isoformat()}"
                candidate_change_events[event_id] = event
        completed_by_performed_date = {
            action_id: action for action_id, action in adopted_actions.items()
            if (latest_feedback[action_id] or {}).get("execution") == Execution.COMPLETE.value
            and _performed_date(latest_feedback[action_id])
            and start <= _performed_date(latest_feedback[action_id]) <= end
        }
        unknown_performed_date = [action for action in decision_actions
                                  if (latest_feedback[action.action_id] or {}).get("execution") == Execution.COMPLETE.value
                                  and _performed_date(latest_feedback[action.action_id]) is None]
        effective = {action.action_id: (latest_feedback[action.action_id] or {}).get("execution")
                     for action in decision_actions}
        unknown_action_feedback = [action for action in window_actions
                                   if action not in valid_feedback]
        period_actions = {action.action_id: action for action in
                          [*decision_actions, *window_actions, *completed_by_performed_date.values()]}
        actions = list(period_actions.values())
        adopted = decision_actions
        feedback = valid_feedback
        completed = completed_feedback

        links = {
            "plan_ids": sorted({plan_id for plan_id, _ in planned_entries}),
            "meal_record_ids": [record.record_id for record in records],
            "action_ids": sorted(period_actions),
        }
        timeline_map = {}
        for plan_id, item in planned_entries:
            slot = canonical_meal_slot(item.meal_slot)
            key = (item.meal_date, slot)
            entry = timeline_map.setdefault(key, {"date": item.meal_date, "slot": slot,
                                                  "planned": [], "recorded": [], "status": "planned"})
            entry["planned"].append({"item_id": item.item_id, "name": item.name, "quantity": item.quantity,
                                     "unit": item.unit, "plan_id": plan_id})
        for record in records:
            slot = canonical_meal_slot(record.meal_slot)
            key = (record.meal_date, slot)
            entry = timeline_map.setdefault(key, {"date": record.meal_date, "slot": slot,
                                                  "planned": [], "recorded": [], "status": "recorded"})
            entry["recorded"].append({"record_id": record.record_id, "name": record.name,
                                      "quantity": record.quantity, "unit": record.unit,
                                      "plan_id": record.plan_id, "plan_item_id": record.plan_item_id})
        timeline = sorted(timeline_map.values(), key=lambda item: (item["date"], slot_order.get(item["slot"], 99)))
        for entry in timeline:
            if entry["planned"] and entry["recorded"]:
                linked_ids = {record.get("plan_item_id") for record in entry["recorded"] if record.get("plan_item_id")}
                entry["status"] = "matched" if any(item["item_id"] in linked_ids for item in entry["planned"]) else "same_slot"
            elif entry["recorded"]:
                entry["status"] = "unplanned"
        unknowns = []
        if not records:
            unknowns.append({"kind": "meal_record", "count": 0, "message": "还没记下吃过的餐食。"})
        unknown_quantity = sum(record.quantity is None for record in records)
        if unknown_quantity:
            unknowns.append({"kind": "quantity", "count": unknown_quantity, "message": "有几餐没填份量。"})
        if unknown_action_feedback:
            unknowns.append({"kind": "action_feedback", "count": len(unknown_action_feedback), "message": "有些建议过了 24 小时还没有反馈，暂不算作完成。"})
        if unknown_performed_date:
            unknowns.append({"kind": "performed_date", "count": len(unknown_performed_date), "message": "有些反馈没填日期，没法算进当周。"})

        insights = []
        if planned_items and not records:
            insights.append({"kind": "plan_gap", "tone": "gentle", "title": "菜单排好了，后来吃了什么？",
                             "body": "如果照着菜单吃了，可以直接从下面的计划补记。",
                             "evidence": f"已安排 {len(planned_items)} 餐，实际记录 0 餐"})
        elif planned_items and len(records) < len(planned_items):
            insights.append({"kind": "plan_gap", "tone": "warm", "title": "有几餐还没记",
                             "body": "对照下面的菜单，看看有没有想补上的。",
                             "evidence": f"已记录 {len(records)} / {len(planned_items)} 餐"})
        elif records and len(records) > len(planned_items) and planned_items:
            insights.append({"kind": "unplanned", "tone": "blue", "title": "有几餐没写进计划",
                             "body": "遇到喜欢的菜，下次也可以排进菜单。",
                             "evidence": f"记录 {len(records)} 餐，计划 {len(planned_items)} 餐"})
        if unknown_quantity:
            insights.append({"kind": "unknown_quantity", "tone": "quiet", "title": "有几餐没填份量",
                             "body": "记得吃了多少的话，点用餐记录里的「修改」就能补上。",
                             "evidence": f"{unknown_quantity} 条记录没有份量"})
        barrier_actions = [action for action in adopted if effective[action.action_id] in {Execution.PARTIAL.value, Execution.NOT_DONE.value}]
        completed_actions = [action for action in adopted if effective[action.action_id] == Execution.COMPLETE.value]
        if len(barrier_actions) >= 2:
            insights.append({"kind": "barrier", "tone": "warm", "title": "有几次没能照着建议吃",
                             "body": "赶时间的话，下次选餐可以选「省点事」。",
                             "evidence": f"{len(barrier_actions)} 次反馈显示部分完成或未完成"})
        if len(completed_actions) >= 2:
            insights.append({"kind": "preference", "tone": "green", "title": "有几次吃得挺顺利",
                             "body": "想再吃一次？去最近餐次里找找那天选的菜。",
                             "evidence": f"{len(completed_actions)} 次反馈显示完成"})

        next_steps = []
        if planned_items and not records:
            next_steps.append("从菜单里补记吃过的菜。")
        if unknown_action_feedback:
            next_steps.append("在最近餐次里补充反馈。")
        if not next_steps:
            next_steps.append("查看这段时间的用餐记录。")

        return {
            "period": {"kind": period, "start": start.isoformat(), "end": end.isoformat(),
                       "timezone": "Asia/Shanghai"},
            "source": "deterministic_template",
            "model_failure_tolerant": True,
            "plan": {"planned_meals": len(planned_items), "plans": len(links["plan_ids"]), "items": [
                {"item_id": item.item_id, "date": item.meal_date, "slot": canonical_meal_slot(item.meal_slot), "name": item.name,
                 "plan_id": plan_id} for plan_id, item in planned_entries]},
            "actual": {"recorded_meals": len(records), "records": [
                {"record_id": record.record_id, "date": record.meal_date, "slot": canonical_meal_slot(record.meal_slot),
                 "name": record.name, "quantity": record.quantity, "unit": record.unit,
                 "source": record.source, "plan_id": record.plan_id} for record in records],
                "coverage": {"numerator": None, "denominator": None, "value": None, "status": "unknown",
                             "message": "尚未确认本回顾期间的预期餐次范围。"},
                "plan_record_count": {"recorded_meals": len(records), "planned_meals": len(planned_items)}},
            "timeline": timeline,
            "nutrition": {"known": 0, "unknown": len(records), "coverage": {
                "numerator": 0, "denominator": len(records), "value": None,
                "status": "unknown" if records else "not_applicable"},
                          "message": "当前记录没有足够的可核验营养数据，未生成营养结论。"},
            "actions": {"adopted": len(adopted), "closed_adoptions": len(window_actions),
                        "feedback_received": len(feedback), "completed": len(completed),
                        "partial": sum((deadline_feedback[action.action_id] or {}).get("execution") == Execution.PARTIAL.value for action in window_actions),
                        "not_done": sum((deadline_feedback[action.action_id] or {}).get("execution") == Execution.NOT_DONE.value for action in window_actions),
                        "unknown": len(unknown_action_feedback),
                        "feedback_coverage": _ratio(len(feedback), len(window_actions)),
                        "completion_among_feedback": _ratio(len(completed), len(feedback)),
                        "feedback_window_hours": int(FEEDBACK_WINDOW.total_seconds() // 3600),
                        "adopted_by_decision_period": len(adopted),
                        "candidate_changes": {"switched": len(candidate_change_events), "modified": 0,
                                              "source_event_ids": sorted(candidate_change_events)}},
            "north_star": {"name": "每周自述已完成的去重微行动数",
                           "value": len(completed_by_performed_date), "unit": "completed_micro_actions",
                           "numerator": len(completed_by_performed_date), "denominator": None,
                           "period_basis": "performed_at", "deduplication_key": "action_id",
                           "action_ids": sorted(completed_by_performed_date)},
            "unknowns": unknowns,
            "insights": insights,
            "next_steps": next_steps,
            "links": links,
        }
