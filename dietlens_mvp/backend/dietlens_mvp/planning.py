"""Deterministic plan, shopping-list, and inventory services."""
from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
import math
from uuid import uuid4
from zoneinfo import ZoneInfo

from .errors import ToolError
from .models import ActiveMealSlotRef, InventoryItem, Plan, PlanItem, ShoppingList, ShoppingListItem

LOCAL_TIMEZONE = ZoneInfo("Asia/Shanghai")

MEAL_SLOTS = {"早餐", "午餐", "晚餐", "breakfast", "lunch", "dinner"}
SLOT_ORDER = {"早餐": 0, "breakfast": 0, "午餐": 1, "lunch": 1, "晚餐": 2, "dinner": 2}
SLOT_CANONICAL = {
    "breakfast": "早餐", "早餐": "早餐",
    "brunch": "早午餐", "早午餐": "早午餐",
    "lunch": "午餐", "午餐": "午餐",
    "afternoon_tea": "下午茶", "下午茶": "下午茶",
    "dinner": "晚餐", "晚餐": "晚餐",
    "supper": "夜宵", "夜宵": "夜宵",
}
SLOT_ALIASES = {
    "早餐": ("早餐", "breakfast"),
    "早午餐": ("早午餐", "brunch"),
    "午餐": ("午餐", "lunch"),
    "下午茶": ("下午茶", "afternoon_tea"),
    "晚餐": ("晚餐", "dinner"),
    "夜宵": ("夜宵", "supper"),
}
UNITS = {"g", "kg", "ml", "l", "个", "份", "件", "包", "瓶"}


def canonical_meal_slot(slot: str) -> str:
    cleaned = (slot or "").strip()
    return SLOT_CANONICAL.get(cleaned.lower(), SLOT_CANONICAL.get(cleaned, cleaned))


def meal_slot_aliases(slot: str) -> tuple[str, ...]:
    canonical = canonical_meal_slot(slot)
    return SLOT_ALIASES.get(canonical, (slot,))


def _quantity(value: object) -> float:
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise ToolError("invalid_quantity")
    return float(value)


def validate_plan(start_date: str, days: int, servings: int, items: list[PlanItem]) -> None:
    try:
        first = date.fromisoformat(start_date)
    except ValueError as exc:
        raise ToolError("invalid_plan_date") from exc
    if days not in (1, 7) or type(servings) is not int or not 1 <= servings <= 20:
        raise ToolError("invalid_plan_shape")
    if not 1 <= len(items) <= days * 3:
        raise ToolError("meal_count_mismatch")
    expected_dates = {(first + timedelta(days=i)).isoformat() for i in range(days)}
    seen: set[tuple[str, str]] = set()
    item_ids: set[str] = set()
    for item in items:
        if item.meal_date not in expected_dates or item.meal_slot not in MEAL_SLOTS:
            raise ToolError("invalid_plan_meal")
        slot_key = (item.meal_date, canonical_meal_slot(item.meal_slot))
        if slot_key in seen:
            raise ToolError("duplicate_plan_meal")
        if not item.item_id.strip() or item.item_id in item_ids:
            raise ToolError("duplicate_plan_item_id")
        seen.add(slot_key)
        item_ids.add(item.item_id)
        if not item.name.strip() or not item.ingredient_id.strip() or item.unit not in UNITS:
            raise ToolError("invalid_plan_item")
        _quantity(item.quantity)


class PlanningService:
    def __init__(self, store):
        self.store = store

    def preview(self, user_id: str, *, start_date: str, days: int, servings: int,
                items: list[PlanItem], plan_id: str | None = None, alternative: bool = False) -> Plan:
        validate_plan(start_date, days, servings, items)
        plan = Plan(plan_id or str(uuid4()), user_id, start_date, days, servings, 1,
                    "draft", deepcopy(items), alternative=alternative)
        return self.store.save_plan(plan)

    def conflicts(self, plan_id: str) -> list[dict]:
        plan = self.store.get_plan(plan_id)
        if not plan:
            raise ToolError("plan_not_found")
        current = [ref for ref in self.store.list_active_meal_slots(plan.user_id) if ref.effective_to is None]
        by_slot = {(ref.meal_date, canonical_meal_slot(ref.meal_slot)): ref for ref in current}
        plans = {saved.plan_id: saved for saved in self.store.list_plans(plan.user_id)}
        result = []
        for item in plan.items:
            ref = by_slot.get((item.meal_date, canonical_meal_slot(item.meal_slot)))
            if ref and (ref.plan_id != plan.plan_id or ref.plan_item_id != item.item_id):
                previous_plan = plans.get(ref.plan_id)
                previous_item = next((entry for entry in previous_plan.items if entry.item_id == ref.plan_item_id), None) if previous_plan else None
                result.append({"item_id": item.item_id, "meal_date": item.meal_date, "meal_slot": item.meal_slot,
                               "current_plan_id": ref.plan_id, "current_plan_item_id": ref.plan_item_id,
                               "current_name": previous_item.name if previous_item else "当前安排"})
        return result

    def confirm(self, plan_id: str, *, operation_key: str | None = None,
                slot_decisions: dict[str, str] | None = None) -> Plan:
        with self.store.transaction():
            plan = self.store.get_plan(plan_id)
            if not plan:
                raise ToolError("plan_not_found")
            key = operation_key or f"plan-confirm:{plan_id}:{plan.version}"
            receipt = self.store.get_receipt(key)
            if receipt:
                if receipt.get("plan_id") != plan_id or receipt.get("slot_decisions", {}) != (slot_decisions or {}):
                    raise ToolError("operation_conflict")
                return self.store.get_plan(receipt["plan_id"]) or plan
            if plan.status == "confirmed":
                return plan
            if plan.status != "draft":
                raise ToolError("plan_not_awaiting_confirmation")
            item_ids = {item.item_id for item in plan.items}
            conflicts = set() if plan.alternative else {item["item_id"] for item in self.conflicts(plan_id)}
            if conflicts and slot_decisions is None:
                raise ToolError("plan_replacement_required")
            if slot_decisions is not None and (set(slot_decisions) != conflicts or any(value not in {"replace", "keep"} for value in slot_decisions.values())):
                raise ToolError("plan_replacement_incomplete")
            activate_ids = (item_ids - conflicts) | {item_id for item_id, choice in (slot_decisions or {}).items() if choice == "replace"}
            if not plan.alternative:
                timestamp = datetime.now(timezone.utc).isoformat()
                replaced_plan_ids = {item["current_plan_id"] for item in self.conflicts(plan_id)
                                     if slot_decisions and slot_decisions.get(item["item_id"]) == "replace"}
                for item in plan.items:
                    if item.item_id not in activate_ids:
                        continue
                    reference = ActiveMealSlotRef(str(uuid4()), plan.user_id, item.meal_date, item.meal_slot,
                                                  plan.plan_id, plan.version, item.item_id, timestamp)
                    self.store.save_active_meal_slot(reference)
                for replaced_plan_id in replaced_plan_ids:
                    for shopping in self.store.list_shopping_lists(replaced_plan_id):
                        if shopping.status == "active":
                            shopping.status = "stale"
                            self.store.save_shopping_list(shopping)
            plan.status = "confirmed"
            plan.alternative = plan.alternative or not activate_ids
            saved = self.store.save_plan(plan)
            self.store.save_receipt(key, {"plan_id": plan.plan_id, "version": saved.version,
                                          "user_id": plan.user_id, "slot_decisions": slot_decisions or {}})
            return saved

    def cancel(self, plan_id: str) -> Plan:
        with self.store.transaction():
            plan = self.store.get_plan(plan_id)
            if not plan or plan.status != "draft":
                raise ToolError("plan_not_cancellable")
            plan.status = "cancelled"
            return self.store.save_plan(plan)

    def activate_alternative(self, plan_id: str, *, slot_decisions: dict[str, str] | None = None) -> Plan:
        with self.store.transaction():
            plan = self.store.get_plan(plan_id)
            if not plan or plan.status != "confirmed" or not plan.alternative:
                raise ToolError("plan_not_alternative")
            conflicts = {item["item_id"] for item in self.conflicts(plan_id)}
            if conflicts and slot_decisions is None:
                raise ToolError("plan_replacement_required")
            if slot_decisions is not None and (set(slot_decisions) != conflicts or any(value not in {"replace", "keep"} for value in slot_decisions.values())):
                raise ToolError("plan_replacement_incomplete")
            activate_ids = {item.item_id for item in plan.items if item.item_id not in conflicts}
            activate_ids.update(item_id for item_id, choice in (slot_decisions or {}).items() if choice == "replace")
            timestamp = datetime.now(timezone.utc).isoformat()
            replaced_plan_ids = {item["current_plan_id"] for item in self.conflicts(plan_id)
                                 if slot_decisions and slot_decisions.get(item["item_id"]) == "replace"}
            for item in plan.items:
                if item.item_id in activate_ids:
                    self.store.save_active_meal_slot(ActiveMealSlotRef(str(uuid4()), plan.user_id, item.meal_date,
                        item.meal_slot, plan.plan_id, plan.version, item.item_id, timestamp))
            for replaced_plan_id in replaced_plan_ids:
                for shopping in self.store.list_shopping_lists(replaced_plan_id):
                    if shopping.status == "active":
                        shopping.status = "stale"
                        self.store.save_shopping_list(shopping)
            plan.alternative = False
            return self.store.save_plan(plan)

    def generate_shopping_list(self, plan_id: str, *, operation_key: str | None = None) -> ShoppingList:
        plan = self.store.get_plan(plan_id)
        if not plan or plan.status != "confirmed":
            raise ToolError("plan_not_confirmed")
        key = operation_key or f"shopping:{plan_id}:{plan.version}"
        receipt = self.store.get_receipt(key)
        if receipt:
            existing = self.store.get_shopping_list(receipt["list_id"])
            if existing:
                return existing
        active_ids = {ref.plan_item_id for ref in self.store.list_active_meal_slots(plan.user_id)
                      if ref.effective_to is None and ref.plan_id == plan_id}
        grouped: dict[tuple[str, str], dict] = {}
        covered = []
        for item in plan.items:
            if item.item_id not in active_ids:
                continue
            covered.append(f"{item.meal_date}|{item.meal_slot}")
            group = grouped.setdefault((item.ingredient_id, item.unit),
                                       {"name": item.ingredient_name or item.name, "quantity": 0.0, "ids": []})
            group["quantity"] += item.quantity
            group["ids"].append(item.item_id)
        items = [ShoppingListItem(str(uuid4()), ingredient, value["name"], value["quantity"], unit,
                                  value["quantity"], source_plan_item_ids=value["ids"])
                 for (ingredient, unit), value in sorted(grouped.items())]
        shopping = ShoppingList(str(uuid4()), plan.user_id, plan.plan_id, plan.version, "active", items,
                                covered_slots=covered)
        self.store.save_shopping_list(shopping)
        self.store.save_receipt(key, {"list_id": shopping.list_id, "plan_id": plan_id, "plan_version": plan.version, "user_id": plan.user_id})
        return shopping

    def inventory_upsert(self, item: InventoryItem) -> InventoryItem:
        if not all(value.strip() for value in (item.inventory_id, item.user_id, item.ingredient_id, item.name)):
            raise ToolError("invalid_inventory_item")
        if item.quantity is not None:
            _quantity(item.quantity)
        if item.quantity_band not in {None, "unknown", "small", "medium", "large"} or item.unit not in UNITS:
            raise ToolError("invalid_inventory_item")
        if item.quantity is None and item.quantity_band is None:
            item.quantity_band = "unknown"
        if item.expires_on:
            try:
                date.fromisoformat(item.expires_on)
            except ValueError as exc:
                raise ToolError("invalid_inventory_item") from exc
        with self.store.transaction():
            return self.store.save_inventory_item(item)

    def inventory_diff(self, shopping_list_id: str) -> list[ShoppingListItem]:
        shopping = self.store.get_shopping_list(shopping_list_id)
        if not shopping or shopping.status != "active":
            raise ToolError("shopping_list_not_active")
        plans = {plan.plan_id: plan for plan in self.store.list_plans(shopping.user_id)}
        references = [ref for ref in self.store.list_active_meal_slots(shopping.user_id)
                      if ref.effective_to is None]
        references.sort(key=lambda ref: (ref.meal_date, SLOT_ORDER.get(ref.meal_slot, 9), ref.effective_from))
        batches = self.store.list_inventory(shopping.user_id)
        remaining = {batch.inventory_id: batch.quantity for batch in batches}
        target_ids = {plan_item_id for item in shopping.items for plan_item_id in item.source_plan_item_ids}
        needs: dict[str, float] = defaultdict(float)
        shortages: dict[str, float] = defaultdict(float)
        uncertain: set[str] = set()
        target_dates: dict[str, list[str]] = defaultdict(list)
        for ref in references:
            plan = plans.get(ref.plan_id)
            plan_item = next((item for item in plan.items if item.item_id == ref.plan_item_id), None) if plan else None
            if plan_item is None:
                continue
            key = f"{plan_item.ingredient_id}\0{plan_item.unit}"
            is_target = ref.plan_id == shopping.plan_id and ref.plan_item_id in target_ids
            if ref.eligibility_status == "needs_recheck":
                if is_target:
                    needs[key] += plan_item.quantity
                    target_dates[key].append(ref.meal_date)
                    uncertain.add(key)
                continue
            eligible = [batch for batch in batches
                        if batch.ingredient_id == plan_item.ingredient_id and batch.unit == plan_item.unit
                        and (batch.expires_on is None or batch.expires_on >= ref.meal_date)]
            eligible.sort(key=lambda batch: (batch.expires_on or "9999-12-31", batch.updated_at))
            demand = plan_item.quantity
            if is_target:
                needs[key] += plan_item.quantity
                target_dates[key].append(ref.meal_date)
            for batch in eligible:
                amount = remaining[batch.inventory_id]
                if amount is None:
                    if is_target:
                        uncertain.add(key)
                    continue
                used = min(amount, demand)
                remaining[batch.inventory_id] = amount - used
                demand -= used
                if demand <= 0:
                    break
            if is_target:
                shortages[key] += demand
        result = []
        for item in shopping.items:
            key = f"{item.ingredient_id}\0{item.unit}"
            amount = max(needs[key] + item.adjustment, 0.0)
            has_unknown = key in uncertain or any(
                batch.quantity is None and batch.ingredient_id == item.ingredient_id and batch.unit == item.unit
                and (batch.expires_on is None or any(day <= batch.expires_on for day in target_dates[key]))
                for batch in batches
            )
            needed = None if has_unknown else max(shortages[key] + item.adjustment, 0.0)
            result.append(ShoppingListItem(item.item_id, item.ingredient_id, item.name, item.quantity,
                                           item.unit, needed, item.purchased, item.source_plan_item_ids,
                                           "unknown" if has_unknown else "shortage" if needed else "covered",
                                           item.purchase_status, item.preparation_status, item.adjustment))
        shopping.stock_checked_at = datetime.now(timezone.utc).isoformat()
        self.store.save_shopping_list(shopping)
        return result

    def cross_plan_summary(self, user_id: str) -> list[dict]:
        today = datetime.now(LOCAL_TIMEZONE).date().isoformat()
        active = [ref for ref in self.store.list_active_meal_slots(user_id)
                  if ref.effective_to is None and ref.meal_date >= today]
        grouped: dict[tuple[str, str], dict] = {}
        plans = {plan.plan_id: plan for plan in self.store.list_plans(user_id)}
        for ref in active:
            plan = plans.get(ref.plan_id)
            item = next((entry for entry in plan.items if entry.item_id == ref.plan_item_id), None) if plan else None
            if not item:
                continue
            group = grouped.setdefault((item.ingredient_id, item.unit), {"ingredient_id": item.ingredient_id,
                "name": item.ingredient_name or item.name, "unit": item.unit, "needed": 0.0, "meal_slots": []})
            group["needed"] += item.quantity
            group["meal_slots"].append(f"{ref.meal_date}|{ref.meal_slot}")
        inventory = self.store.list_inventory(user_id)
        remaining = {batch.inventory_id: batch.quantity for batch in inventory}
        shortages: dict[tuple[str, str], float] = defaultdict(float)
        uncertain: set[tuple[str, str]] = set()
        for ref in sorted(active, key=lambda entry: (entry.meal_date, SLOT_ORDER.get(entry.meal_slot, 9), entry.effective_from)):
            plan = plans.get(ref.plan_id)
            item = next((entry for entry in plan.items if entry.item_id == ref.plan_item_id), None) if plan else None
            if not item:
                continue
            key = (item.ingredient_id, item.unit)
            if ref.eligibility_status == "needs_recheck":
                uncertain.add(key)
                continue
            demand = item.quantity
            batches = [batch for batch in inventory if batch.ingredient_id == item.ingredient_id and batch.unit == item.unit
                       and (batch.expires_on is None or batch.expires_on >= ref.meal_date)]
            batches.sort(key=lambda batch: (batch.expires_on or "9999-12-31", batch.updated_at))
            for batch in batches:
                amount = remaining[batch.inventory_id]
                if amount is None:
                    uncertain.add(key)
                    continue
                used = min(amount, demand)
                remaining[batch.inventory_id] = amount - used
                demand -= used
                if demand <= 0:
                    break
            shortages[key] += demand
        result = []
        for group in grouped.values():
            key = (group["ingredient_id"], group["unit"])
            if key in uncertain:
                needed = None
                status = "unknown"
            else:
                needed = shortages[key]
                status = "shortage" if needed else "covered"
            result.append({**group, "needed": needed, "gap_status": status})
        return result
