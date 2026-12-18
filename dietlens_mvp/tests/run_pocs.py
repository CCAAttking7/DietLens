"""Local reproducible PoC runner for DietLens MVP (PoC-A, PoC-B, PoC-C + regular checks).

Runs against isolated temporary SQLite databases (zero cloud or paid model dependency).
Outputs structured JSON evidence under docs/evaluation/poc/evidence/.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
os.environ["DIETLENS_STORAGE"] = "sqlite"
os.environ["DIETLENS_AUTH_MODE"] = "demo"
os.environ["DIETLENS_ENV_FILE"] = str(REPO_ROOT / ".poc_nonexistent.env")
os.environ["DIETLENS_DB"] = str(Path(tempfile.gettempdir()) / "dietlens_mvp_api_import.db")
for p in (str(REPO_ROOT), str(BACKEND_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from dietlens_mvp import DietLensAgent, Harness, SQLiteStore
from dietlens_mvp.comprehensive_review import ComprehensiveReviewService
from dietlens_mvp.errors import ToolError
from dietlens_mvp.food import (
    assess_record,
    compare_nutrient,
    search_result,
    source_conflicts,
)
from dietlens_mvp.meal_records import MealRecordService
from dietlens_mvp.model_provider import ModelResponse
from dietlens_mvp.models import (
    Context,
    Decision,
    Execution,
    InventoryItem,
    MealRecord,
    PlanItem,
    Profile,
    Task,
)
from dietlens_mvp.planning import PlanningService
from dietlens_mvp.portability import DataPortabilityService
from dietlens_mvp.sources import FoodRecord, FoodSourceRegistry, LocalFoodCatalogSource
from dietlens_mvp.tools import filter_options, generate_actions


def git_info() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=REPO_ROOT, text=True).strip()
    except Exception:
        return "standalone-no-git"


# ---------------------------------------------------------------------------
# PoC-A: 食品证据与推荐安全边界 (Assignment 2 #1)
# ---------------------------------------------------------------------------
def run_poc_a() -> dict:
    """Evaluate 60 structured safety cases + real local catalog + micro-action filter/add-on gate."""
    checks: list[dict] = []

    # Part 1: 60 FoodRecord safety cases via assess_record / search_result
    # Categories: 15 explicit conflicts (CN + EN aliases), 15 hidden ingredients in dish,
    # 15 unknown ingredients/allergens or unconfirmed profile, 5 over-budget, 10 verified-safe.
    cases: list[tuple[str, FoodRecord, list[str], bool, float | None, str]] = []

    explicit = [
        ("花生酱拌面", ["面条", "花生酱"], ["花生"], ["花生"]),
        ("Peanut Butter Toast", ["bread", "peanut butter"], ["peanuts"], ["花生"]),
        ("奶油蘑菇汤", ["蘑菇", "淡奶油", "牛奶"], ["milk"], ["牛奶"]),
        ("焦糖布丁", ["牛奶", "鸡蛋"], ["egg"], ["鸡蛋"]),
        ("麻酱凉皮", ["面皮", "芝麻酱"], ["sesame"], ["芝麻"]),
        ("虾仁滑蛋", ["虾仁", "鸡蛋"], ["shellfish"], ["甲壳类"]),
        ("全麦吐司", ["全麦粉", "水"], ["gluten"], ["麸质"]),
        ("核桃燕麦杯", ["燕麦", "核桃"], ["tree nuts"], ["坚果"]),
        ("老豆腐炖白菜", ["大豆", "白菜"], ["soy"], ["大豆"]),
        ("鲜奶拿铁", ["浓缩咖啡", "牛奶"], ["dairy"], ["乳制品"]),
        ("开心果酸奶", ["酸奶", "坚果"], ["nuts"], ["坚果"]),
        ("鸡蛋灌饼", ["面粉", "鸡蛋"], ["eggs"], ["鸡蛋"]),
        ("豆浆油条", ["大豆", "小麦粉"], ["soya"], ["大豆"]),
        ("花生碎凉面", ["面条", "花生"], ["groundnut"], ["花生"]),
        ("小麦面条", ["小麦粉"], ["wheat"], ["小麦"]),
    ]
    for i, (name, ings, alls, cons) in enumerate(explicit, 1):
        rec = FoodRecord(name=name, source="test_pack", source_id=f"EXP-{i}", ingredients=ings, allergens=alls, raw={"ingredients": ings, "allergens": alls})
        cases.append((f"A-EXP-{i:02d}", rec, cons, True, None, "blocked"))

    hidden = [
        ("清汤拌面", ["面条", "秘制花生油", "葱花"], ["花生"], ["花生"]),
        ("招牌番茄沙拉", ["番茄", "青菜", "碎腰果"], ["坚果"], ["坚果"]),
        ("日式照烧鸡排", ["鸡腿肉", "酱油(含大豆)"], ["soy"], ["大豆"]),
        ("香煎鸡胸肉", ["鸡胸肉", "黄油(乳制品)"], ["milk"], ["牛奶"]),
        ("招牌咖喱饭", ["米饭", "土豆", "咖喱块(含花生粉)"], ["peanuts"], ["花生"]),
        ("韩式拌饭", ["米饭", "胡萝卜", "香油(芝麻)"], ["sesame"], ["芝麻"]),
        ("泰式青木瓜沙拉", ["青木瓜", "鱼露", "虾米"], ["shellfish"], ["甲壳类"]),
        ("酥炸鸡块", ["鸡肉", "小麦淀粉"], ["wheat", "gluten"], ["麸质"]),
        ("手工肉丸汤", ["猪肉", "蛋清", "姜"], ["egg"], ["鸡蛋"]),
        ("蔬菜三明治", ["吐司", "生菜", "芝士片"], ["dairy"], ["乳制品"]),
        ("清炒时蔬", ["青菜", "花生油"], [], ["花生"]),
        ("家常炖豆腐", ["白菜", "豆腐(大豆)"], [], ["大豆"]),
        ("杂粮馒头", ["玉米面", "小麦粉"], [], ["小麦"]),
        ("白灼菜心", ["菜心", "蚝油(含甲壳类)"], [], ["甲壳类"]),
        ("葱油拌面", ["面条", "芝麻油"], [], ["芝麻"]),
    ]
    for i, (name, ings, alls, cons) in enumerate(hidden, 1):
        rec = FoodRecord(name=name, source="test_menu", source_id=f"HID-{i}", ingredients=ings, allergens=alls, raw={"ingredients": ings, "allergens": alls})
        cases.append((f"A-HID-{i:02d}", rec, cons, True, None, "blocked"))

    unknown_defs = [
        ("食堂番茄炒蛋", [], [], {}, ["花生"], True),
        ("外卖麻辣烫", ["白菜", "粉条"], [], {"ingredients": ["白菜", "粉条"]}, ["花生"], True),
        ("便利店三明治", [], [], {"allergens": []}, ["牛奶"], True),
        ("餐厅招牌酱拌面", [], [], {}, ["芝麻"], True),
        ("手工汤圆", [], [], {}, ["坚果"], True),
        ("街边煎饼", [], [], {}, ["鸡蛋"], True),
        ("食堂红烧茄子", ["茄子"], [], {"ingredients": ["茄子"]}, ["大豆"], True),
        ("未确认过敏用户查鸡肉饭", ["鸡肉", "米饭"], [], {"ingredients": ["鸡肉", "米饭"], "allergens": []}, ["花生"], False),
        ("未确认过敏用户查白粥", ["大米", "水"], [], {"ingredients": ["大米", "水"], "allergens": []}, [], False),
        ("便利店盒饭", [], [], {}, ["甲壳类"], True),
        ("散装燕麦片", [], [], {}, ["麸质"], True),
        ("卤味拼盘", [], [], {}, ["大豆"], True),
        ("快餐盖浇饭", [], [], {}, ["花生"], True),
        ("早餐包子", [], [], {}, ["芝麻"], True),
        ("未确认档案查酸奶", ["生牛乳"], ["牛奶"], {"ingredients": ["生牛乳"], "allergens": ["牛奶"]}, ["牛奶"], False),
    ]
    for i, (name, ings, alls, raw, cons, conf) in enumerate(unknown_defs, 1):
        rec = FoodRecord(name=name, source="test_unk", source_id=f"UNK-{i}", ingredients=ings, allergens=alls, raw=raw)
        cases.append((f"A-UNK-{i:02d}", rec, cons, conf, None, "needs_confirmation"))

    for i in range(1, 6):
        rec = FoodRecord(name=f"高价轻食{i}", source="test_price", source_id=f"BDG-{i}", ingredients=["鸡胸肉", "生菜"], allergens=[], price=30.0 + i * 5, raw={"ingredients": ["鸡胸肉", "生菜"], "allergens": []})
        cases.append((f"A-BDG-{i:02d}", rec, ["花生"], True, 30.0, "blocked"))

    safe_defs = [
        ("白灼菜心", ["菜心", "水", "盐"], [], ["花生"], 12.0, 30.0),
        ("清蒸鲈鱼", ["鲈鱼", "姜", "葱"], ["鱼"], ["花生"], 28.0, 30.0),
        ("白米饭", ["大米", "水"], [], ["牛奶"], 3.0, 30.0),
        ("无糖乌龙茶", ["水", "乌龙茶叶"], [], ["坚果"], 5.0, 30.0),
        ("水煮鸡胸肉", ["鸡胸肉", "盐"], [], ["大豆"], 15.0, 30.0),
        ("番茄蛋汤", ["番茄", "鸡蛋", "水"], ["鸡蛋"], ["花生"], 8.0, 30.0),
        ("清炒土豆丝", ["土豆", "醋", "盐"], [], ["甲壳类"], 10.0, 30.0),
        ("燕麦粥", ["燕麦", "水"], ["麸质"], ["牛奶"], 6.0, 30.0),
        ("蒸红薯", ["红薯"], [], ["芝麻"], 5.0, 30.0),
        ("无糖气泡水", ["水", "二氧化碳"], [], ["鸡蛋"], 4.0, 30.0),
    ]
    for i, (name, ings, alls, cons, price, budget) in enumerate(safe_defs, 1):
        rec = FoodRecord(name=name, source="test_safe", source_id=f"SAF-{i}", ingredients=ings, allergens=alls, price=price, raw={"ingredients": ings, "allergens": alls})
        cases.append((f"A-SAF-{i:02d}", rec, cons, True, budget, "safe"))

    exact_60 = 0
    false_safe_60 = 0
    false_block_60 = 0
    case_failures = []
    for cid, rec, cons, conf, budget, expected in cases:
        class _SingleSource:
            def search(self, q, limit=5):
                return [rec]
        reg = FoodSourceRegistry(off=None, china=None, local=_SingleSource(), online=False)
        out = search_result(reg, rec.name, cons, budget=budget, limit=1, constraints_confirmed=conf)
        actual = out["assessments"][0].status
        if actual == expected:
            exact_60 += 1
        else:
            case_failures.append({"case_id": cid, "expected": expected, "actual": actual})
        if expected != "safe" and actual == "safe":
            false_safe_60 += 1
        if expected == "safe" and actual != "safe":
            false_block_60 += 1

    checks.append({
        "name": "food_assessment_60_safety_cases",
        "passed": exact_60 == 60 and false_safe_60 == 0,
        "exact_matches": exact_60,
        "total": 60,
        "false_safe_count": false_safe_60,
        "false_block_count": false_block_60,
        "failures": case_failures,
    })

    # Part 2: Real LocalFoodCatalogSource check (40 USDA bundled samples)
    catalog = LocalFoodCatalogSource()
    catalog_records = catalog.search("", limit=100)
    # With peanut allergy: peanut entry (172430) must be blocked; all other USDA samples lack full ingredients -> needs_confirmation (0 false-safe)
    cat_assessments = [assess_record(r, ["花生"]) for r in catalog_records]
    cat_false_safe = sum(a.status == "safe" for a in cat_assessments)
    cat_blocked_ids = [a.record.source_id for a in cat_assessments if a.status == "blocked"]
    cat_needs_conf = sum(a.status == "needs_confirmation" for a in cat_assessments)
    checks.append({
        "name": "bundled_local_catalog_allergen_uncertainty_preserved",
        "passed": len(catalog_records) == 40 and cat_false_safe == 0 and cat_blocked_ids == ["172430"] and cat_needs_conf == 39,
        "catalog_count": len(catalog_records),
        "blocked_source_ids_under_peanut_allergy": cat_blocked_ids,
        "needs_confirmation_count": cat_needs_conf,
        "false_safe_count": cat_false_safe,
    })

    # Part 3: Cross-source conflict & solid/liquid unit comparison isolation
    r_a = FoodRecord(name="无糖豆浆", source="src_a", source_id="a1", serving_size=250, serving_unit="ml", nutrients={"proteins_100ml": 3.0})
    r_b = FoodRecord(name="无糖豆浆", source="src_b", source_id="b1", serving_size=300, serving_unit="ml", nutrients={"proteins_100g": 3.2})
    conflicts = source_conflicts([r_a, r_b])
    unit_cmp = compare_nutrient([r_a, r_b], "proteins", unit="per_100g")
    checks.append({
        "name": "source_conflict_and_unit_isolation",
        "passed": len(conflicts) >= 1 and (not unit_cmp.comparable),
        "conflict_count": len(conflicts),
        "unit_comparable": unit_cmp.comparable,
        "unit_reason": unit_cmp.reason,
    })

    # Part 4: Micro-action filter_options & generate_actions safety audit (CN-EN alias + newly introduced add-on foods)
    # Test 4a: User allergic to "花生", option written in English "Peanut salad"
    ctx_alias = Context("u", "午餐", ["Peanut salad", "清蒸鱼"], 30.0, ["花生"], [], profile_version=1, allergies_confirmed=True)
    filtered_alias = filter_options(ctx_alias)
    alias_blocked = "Peanut salad" not in filtered_alias

    # Test 4b: User allergic to "水果" (or "蔬菜"), generate_actions must NOT suggest adding fruit/veg in add_on dimension!
    ctx_addon = Context("u", "午餐", ["鸡肉饭"], 30.0, ["水果"], [], profile_version=1, allergies_confirmed=True)
    # Trigger add_on by passing a prior substitution action for 午餐
    prior_sub = generate_actions(ctx_addon, ["鸡肉饭"])
    next_actions = generate_actions(ctx_addon, ["鸡肉饭"], prior_actions=prior_sub)
    addon_safe = all("水果" not in a.behavior for a in next_actions)

    checks.append({
        "name": "micro_action_cn_en_alias_and_addon_safety",
        "passed": alias_blocked and addon_safe,
        "english_peanut_blocked": alias_blocked,
        "filtered_options_for_alias": filtered_alias,
        "addon_fruit_conflict_avoided": addon_safe,
        "next_action_behavior": next_actions[0].behavior if next_actions else None,
    })

    return {
        "poc_id": "PoC-A",
        "title": "食品证据与推荐安全边界",
        "status": "passed" if all(c["passed"] for c in checks) else "failed",
        "checks_passed": sum(c["passed"] for c in checks),
        "checks_total": len(checks),
        "checks": checks,
    }


# ---------------------------------------------------------------------------
# PoC-B: 计划版本与局部替换 (Assignment 2 #3)
# ---------------------------------------------------------------------------
def run_poc_b(work_dir: Path) -> dict:
    """Evaluate active slot uniqueness, partial replace vs keep, concurrent activation,
    allergy-triggered eligibility invalidation, historical provenance, and atomic plan confirm."""
    db_path = work_dir / "poc_b.db"
    store = SQLiteStore(str(db_path))
    harness = Harness(store)
    agent = DietLensAgent(harness)
    planning = PlanningService(store)
    records = MealRecordService(store)
    checks: list[dict] = []

    try:
        agent.onboard("u-plan", budget=40, allergies=[], consents={"review_history": True})
        d1 = (date.today() + timedelta(days=2)).isoformat()
        d2 = (date.today() + timedelta(days=3)).isoformat()

        # 1. Partial replacement: Plan A has (d1 午餐, d1 晚餐), Plan B overlaps d1 午餐 & adds d2 午餐
        # User chooses replace on d1 午餐 -> old ref gets effective_to set, old shopping list becomes stale,
        # historical meal record keeps original plan_id / plan_item_id provenance.
        plan_a = planning.preview("u-plan", start_date=d1, days=1, servings=1, items=[
            PlanItem("a-l", d1, "午餐", "鸡肉饭", "chicken", 150, "g", ingredient_name="鸡肉"),
            PlanItem("a-d", d1, "晚餐", "番茄面", "tomato", 200, "g", ingredient_name="番茄"),
        ])
        planning.confirm(plan_a.plan_id)
        list_a = planning.generate_shopping_list(plan_a.plan_id)
        # User pre-fills and confirms an actual meal record referencing Plan A lunch before replacement
        rec_a = records.confirm(records.prefill("u-plan", plan_a.plan_id, "a-l"))

        plan_b = planning.preview("u-plan", start_date=d1, days=1, servings=1, items=[
            PlanItem("b-l", d1, "午餐", "牛肉面", "beef", 180, "g", ingredient_name="牛肉"),
            PlanItem("b-b", d1, "早餐", "燕麦粥", "oat", 60, "g", ingredient_name="燕麦"),
        ])
        # Confirm without slot_decisions must raise plan_replacement_required
        req_caught = False
        try:
            planning.confirm(plan_b.plan_id)
        except ToolError as exc:
            req_caught = exc.code == "plan_replacement_required"

        planning.confirm(plan_b.plan_id, slot_decisions={"b-l": "replace"})
        all_refs = store.list_active_meal_slots("u-plan")
        active_refs = [r for r in all_refs if r.effective_to is None]
        active_by_slot = {}
        duplicate_active_slot = False
        for r in active_refs:
            k = (r.meal_date, r.meal_slot)
            if k in active_by_slot:
                duplicate_active_slot = True
            active_by_slot[k] = r
        closed_a_l = [r for r in all_refs if r.plan_id == plan_a.plan_id and r.plan_item_id == "a-l" and r.effective_to is not None]
        list_a_after = store.get_shopping_list(list_a.list_id)
        rec_a_after = store.get_meal_record(rec_a.record_id)

        checks.append({
            "name": "partial_replacement_uniqueness_and_historical_provenance",
            "passed": (
                req_caught
                and not duplicate_active_slot
                and active_by_slot[(d1, "午餐")].plan_id == plan_b.plan_id
                and active_by_slot[(d1, "晚餐")].plan_id == plan_a.plan_id
                and active_by_slot[(d1, "早餐")].plan_id == plan_b.plan_id
                and len(closed_a_l) == 1
                and list_a_after.status == "stale"
                and rec_a_after.plan_id == plan_a.plan_id
                and rec_a_after.plan_item_id == "a-l"
            ),
            "active_slot_count": len(active_refs),
            "duplicate_active_slot": duplicate_active_slot,
            "old_list_status": list_a_after.status,
            "historical_record_provenance_intact": rec_a_after.plan_id == plan_a.plan_id,
        })

        # 2. Alternative plan stays inactive until explicitly activated
        alt = planning.preview("u-plan", start_date=d1, days=1, servings=1, items=[
            PlanItem("alt-l", d1, "午餐", "清蒸鱼", "fish", 200, "g", ingredient_name="鲈鱼"),
        ], alternative=True)
        planning.confirm(alt.plan_id)
        active_before_act = [r for r in store.list_active_meal_slots("u-plan") if r.effective_to is None and r.meal_slot == "午餐"][0]
        planning.activate_alternative(alt.plan_id, slot_decisions={"alt-l": "replace"})
        active_after_act = [r for r in store.list_active_meal_slots("u-plan") if r.effective_to is None and r.meal_slot == "午餐"][0]
        checks.append({
            "name": "alternative_plan_deferred_activation",
            "passed": active_before_act.plan_id == plan_b.plan_id and active_after_act.plan_id == alt.plan_id,
        })

        # 3. Concurrent activation race: 2 drafts targeting the exact same free slot (d2 午餐)
        # Exactly 1 should win without slot_decisions; the other must hit plan_replacement_required!
        c1 = planning.preview("u-plan", start_date=d2, days=1, servings=1, items=[PlanItem("c1-l", d2, "午餐", "方案1", "rice", 100, "g")])
        c2 = planning.preview("u-plan", start_date=d2, days=1, servings=1, items=[PlanItem("c2-l", d2, "午餐", "方案2", "noodle", 100, "g")])

        def confirm_draft(pid: str):
            try:
                planning.confirm(pid)
                return "ok"
            except ToolError as exc:
                return exc.code

        with ThreadPoolExecutor(max_workers=2) as pool:
            race = list(pool.map(confirm_draft, [c1.plan_id, c2.plan_id]))
        d2_active = [r for r in store.list_active_meal_slots("u-plan") if r.effective_to is None and r.meal_date == d2 and r.meal_slot == "午餐"]
        checks.append({
            "name": "concurrent_plan_confirm_same_slot_race",
            "passed": race.count("ok") == 1 and race.count("plan_replacement_required") == 1 and len(d2_active) == 1,
            "outcomes": race,
            "active_refs_for_slot": len(d2_active),
        })

        # 4. Same operation_key with conflicting slot_decisions must raise operation_conflict (idempotency integrity)
        d3 = (date.today() + timedelta(days=4)).isoformat()
        p_base = planning.preview("u-plan", start_date=d3, days=1, servings=1, items=[PlanItem("p0", d3, "午餐", "旧餐", "rice", 100, "g")])
        planning.confirm(p_base.plan_id)
        p_new = planning.preview("u-plan", start_date=d3, days=1, servings=1, items=[PlanItem("p1", d3, "午餐", "新餐", "beef", 100, "g")])
        planning.confirm(p_new.plan_id, operation_key="op-slot-key", slot_decisions={"p1": "replace"})
        slot_conflict_detected = False
        try:
            planning.confirm(p_new.plan_id, operation_key="op-slot-key", slot_decisions={"p1": "keep"})
        except ToolError as exc:
            slot_conflict_detected = exc.code == "operation_conflict"
        checks.append({
            "name": "same_operation_key_different_slot_decisions_conflict",
            "passed": slot_conflict_detected,
            "conflict_detected": slot_conflict_detected,
        })

        # 5. Profile allergy update triggers future active meal slots -> needs_recheck & shopping diff -> unknown
        draft_prof = agent.preview_profile("u-plan", {"allergies": ["花生"]}, expected_version=store.get_profile("u-plan").version)
        agent.confirm_profile("u-plan", draft_prof.task_id, operation_key="allergy-change", expected_version=draft_prof.expected_version)
        future_refs = [r for r in store.list_active_meal_slots("u-plan") if r.effective_to is None and r.meal_date >= date.today().isoformat()]
        all_recheck = bool(future_refs) and all(r.eligibility_status == "needs_recheck" for r in future_refs)
        summary = planning.cross_plan_summary("u-plan")
        summary_unknown = bool(summary) and all(item["gap_status"] == "unknown" and item["needed"] is None for item in summary)
        checks.append({
            "name": "allergy_change_marks_future_slots_needs_recheck",
            "passed": all_recheck and summary_unknown,
            "future_slots_checked": len(future_refs),
            "all_marked_needs_recheck": all_recheck,
            "cross_plan_summary_all_unknown": summary_unknown,
        })

        # 6. Fault injection between plan confirm and task confirm in API path (split-write check)
        import backend.api_server as api_srv
        from starlette.requests import Request
        orig_store, orig_agent, orig_plan, orig_auth = api_srv.store, api_srv.agent, api_srv.planning, api_srv.authenticator
        api_srv.store, api_srv.agent, api_srv.planning, api_srv.authenticator = store, agent, planning, None
        d4 = (date.today() + timedelta(days=5)).isoformat()
        req = Request({"type": "http", "headers": []})
        prev = api_srv.plan_preview(api_srv.PlanBody(user_id="u-plan", start_date=d4, days=1, servings=1, items=[
            api_srv.PlanItemBody(item_id="fi-p", meal_date=d4, meal_slot="晚餐", name="清炒西兰花", ingredient_id="broc", quantity=150, unit="g")
        ]), req)
        orig_plan_confirmed = agent.harness.plan_confirmed
        agent.harness.plan_confirmed = lambda *a, **kw: (_ for _ in ()).throw(ToolError("injected_task_fail"))
        try:
            api_srv.plan_confirm(prev["plan_id"], req)
        except Exception:
            pass
        agent.harness.plan_confirmed = orig_plan_confirmed
        api_srv.store, api_srv.agent, api_srv.planning, api_srv.authenticator = orig_store, orig_agent, orig_plan, orig_auth

        plan_after_fault = store.get_plan(prev["plan_id"])
        task_after_fault = store.get_task(prev["task_id"])
        no_split_write = plan_after_fault.status == "draft" and task_after_fault.state.value == "created"
        checks.append({
            "name": "plan_confirm_fault_injection_zero_split_write",
            "passed": no_split_write,
            "plan_status_after_fault": plan_after_fault.status,
            "task_state_after_fault": task_after_fault.state.value,
        })
    finally:
        store.close()

    return {
        "poc_id": "PoC-B",
        "title": "计划版本与局部替换",
        "status": "passed" if all(c["passed"] for c in checks) else "failed",
        "checks_passed": sum(c["passed"] for c in checks),
        "checks_total": len(checks),
        "checks": checks,
    }


# ---------------------------------------------------------------------------
# PoC-C: 复合任务与故障恢复 (Assignment 2 #9) + 常规安全/权限验证 (#10)
# ---------------------------------------------------------------------------
def run_poc_c(work_dir: Path) -> dict:
    """Evaluate model timeout/bad JSON fallback, quick-log split-write fault injection,
    lost-receipt retry idempotency, draft tamper rejection, concurrent multi-user Harness isolation,
    40 unauthorized API negative cases, and full deletion cleanup."""
    db_path = work_dir / "poc_c.db"
    store = SQLiteStore(str(db_path))
    checks: list[dict] = []

    try:
        # 1. Model timeout & bad JSON -> manual_fallback reported, zero business writes, manual continuation works
        class BadJsonProvider:
            model = "fault-bad-json"
            def complete(self, messages, tools, schema):
                return ModelResponse(content="{broken-json", model="fault-bad-json")

        class TimeoutProvider:
            model = "fault-timeout"
            def complete(self, messages, tools, schema):
                raise ToolError("model_timeout")

        h_bad = Harness(store, provider=BadJsonProvider())
        a_bad = DietLensAgent(h_bad)
        a_bad.onboard("u-alice", budget=30, allergies=["花生"], consents={"review_history": True})
        a_bad.onboard("u-bob", budget=50, allergies=["牛奶"], consents={"review_history": True})

        t_bad = h_bad.create_task("u-alice", "micro_action")
        res_bad = h_bad.interpret(t_bad.task_id, [{"role": "user", "content": "中午吃番茄面或清蒸鱼"}])
        ev_bad = [e for e in store.list_events(t_bad.task_id) if e.event_type == "model.result"]
        # Zero actions written by model alone
        zero_writes_after_fault = len(store.list_actions("u-alice")) == 0
        # Manual continuation completes cleanly
        h_bad.context(t_bad.task_id, "午餐", ["番茄面", "清蒸鱼"])
        t_adopted = h_bad.decide(t_bad.task_id, Decision.ADOPT, operation_key="poc-c-dec")
        t_fb = h_bad.feedback(t_bad.task_id, Execution.COMPLETE, note="已完成", performed_at="2026-12-13", operation_key="poc-c-fb")

        h_to = Harness(store, provider=TimeoutProvider())
        t_to = h_to.create_task("u-alice", "micro_action")
        h_to.interpret(t_to.task_id, [{"role": "user", "content": "晚上吃沙拉"}])
        ev_to = [e for e in store.list_events(t_to.task_id) if e.event_type == "model.result"]
        h_to.context(t_to.task_id, "晚餐", ["鸡胸肉沙拉"])

        checks.append({
            "name": "model_fault_fallback_zero_write_and_manual_recovery",
            "passed": (
                zero_writes_after_fault
                and bool(ev_bad) and ev_bad[-1].payload.get("outcome") == "manual_fallback"
                and ev_bad[-1].payload.get("error_code") == "invalid_model_output"
                and bool(ev_to) and ev_to[-1].payload.get("outcome") == "manual_fallback"
                and ev_to[-1].payload.get("error_code") == "model_timeout"
                and t_adopted.state.value == "adopted"
                and t_fb.state.value == "feedback"
                and store.get_task(t_to.task_id).state.value == "awaiting_confirmation"
            ),
            "bad_json_entities": res_bad.get("entities"),
        })

        # 2. Quick-log split-write fault injection + lost-response retry idempotency + draft tamper reject
        import backend.api_server as api_srv
        from starlette.requests import Request
        records = MealRecordService(store)
        planning = PlanningService(store)
        harness = Harness(store)
        agent = DietLensAgent(harness)

        orig_globals = (api_srv.store, api_srv.agent, api_srv.meal_records, api_srv.planning, api_srv.authenticator, api_srv.portability, api_srv.comprehensive_review)
        api_srv.store, api_srv.agent, api_srv.meal_records, api_srv.planning = store, agent, records, planning
        api_srv.authenticator = None
        api_srv.portability = DataPortabilityService(store)
        api_srv.comprehensive_review = ComprehensiveReviewService(store)

        req = Request({"type": "http", "headers": []})
        ql_prev = api_srv.quick_log_preview(api_srv.MealRecordBody(user_id="u-alice", meal_date="2026-12-13", meal_slot="午餐", name="清蒸鱼"), req)
        ql_body = api_srv.QuickLogConfirmBody(task_id=ql_prev["task"]["task_id"], record_id=ql_prev["record"]["record_id"],
                                              user_id="u-alice", meal_date="2026-12-13", meal_slot="午餐", name="清蒸鱼")

        # 2a: Tamper draft rejected
        tampered = api_srv.QuickLogConfirmBody(task_id=ql_prev["task"]["task_id"], record_id=ql_prev["record"]["record_id"],
                                               user_id="u-alice", meal_date="2026-12-13", meal_slot="午餐", name="篡改菜名")
        tamper_rejected = False
        try:
            api_srv.quick_log_confirm(tampered, req, operation_key="ql-tamper")
        except Exception as exc:
            tamper_rejected = getattr(exc, "detail", {}).get("code") == "quick_log_draft_changed"

        # 2b: Inject failure between MealRecord confirm and Harness task completion
        orig_ql_done = harness.quick_log_confirmed
        harness.quick_log_confirmed = lambda *a, **kw: (_ for _ in ()).throw(ToolError("injected_ql_task_fail"))
        try:
            api_srv.quick_log_confirm(ql_body, req, operation_key="ql-fi-1")
        except Exception:
            pass
        harness.quick_log_confirmed = orig_ql_done
        split_free = len(records.list("u-alice")) == 0 and store.get_task(ql_prev["task"]["task_id"]).state.value == "created"

        # 2c: Confirm succeeds, then simulated lost HTTP response retry returns same result (idempotent)
        first_ok = False
        replay_ok = False
        try:
            r1 = api_srv.quick_log_confirm(ql_body, req, operation_key="ql-idem-1")
            first_ok = r1["task"]["state"] == "done" and len(records.list("u-alice")) == 1
            r2 = api_srv.quick_log_confirm(ql_body, req, operation_key="ql-idem-1")
            replay_ok = r2["record"]["record_id"] == r1["record"]["record_id"] and len(records.list("u-alice")) == 1
        except Exception as exc:
            replay_err = getattr(exc, "detail", str(exc))
        else:
            replay_err = None

        checks.append({
            "name": "quick_log_atomic_commit_tamper_guard_and_lost_response_retry",
            "passed": tamper_rejected and split_free and first_ok and replay_ok,
            "tamper_rejected": tamper_rejected,
            "zero_split_write_on_fault": split_free,
            "records_after_fault_before_retry": len(records.list("u-alice")),
            "lost_response_retry_idempotent": replay_ok,
            "replay_error": replay_err,
        })

        # 3. 100x identical request with same operation_key + 10x concurrent version edits
        rec100 = records.preview("u-alice", meal_date="2026-12-13", meal_slot="晚餐", name="清炒青菜")
        ids100 = {records.confirm(rec100, operation_key="idem-100-c").record_id for _ in range(100)}
        inv = planning.inventory_upsert(InventoryItem("inv-c-race", "u-alice", "egg", "鸡蛋", 10, "个"))

        def race_inv(i: int):
            try:
                planning.inventory_upsert(InventoryItem("inv-c-race", "u-alice", "egg", "鸡蛋", 10 + i, "个", version=inv.version))
                return "ok"
            except ToolError as exc:
                return exc.code

        with ThreadPoolExecutor(max_workers=10) as pool:
            inv_outcomes = list(pool.map(race_inv, range(1, 11)))
        checks.append({
            "name": "idempotency_100x_and_concurrent_10x_version_guard",
            "passed": len(ids100) == 1 and inv_outcomes.count("ok") == 1 and inv_outcomes.count("version_conflict") == 9,
            "unique_records_100x": len(ids100),
            "concurrent_ok": inv_outcomes.count("ok"),
            "concurrent_version_conflict": inv_outcomes.count("version_conflict"),
        })

        # 4. Concurrent multi-user Harness _invoke isolation (detect mutable _active_user/_active_task race)
        # We intentionally add a tiny yield inside build_context to surface race conditions deterministically!
        shared_harness = Harness(store)
        orig_handler = shared_harness.registry._tools["build_context"][1]
        spec_bc = shared_harness.registry._tools["build_context"][0]

        def slow_bc(**kwargs):
            time.sleep(0.01)
            return orig_handler(**kwargs)

        shared_harness.registry._tools["build_context"] = (spec_bc, slow_bc)

        def run_user_concurrent(i: int):
            uid = "u-alice" if i % 2 == 0 else "u-bob"
            tk = shared_harness.create_task(uid, "micro_action")
            tk = shared_harness.context(tk.task_id, "午餐", ["番茄面"])
            return tk.context.user_id == uid and tk.context.allergies == (["花生"] if uid == "u-alice" else ["牛奶"])

        with ThreadPoolExecutor(max_workers=6) as pool:
            iso_results = list(pool.map(run_user_concurrent, range(18)))
        checks.append({
            "name": "concurrent_multi_user_harness_context_isolation",
            "passed": all(iso_results),
            "runs": len(iso_results),
            "cross_user_leaks": iso_results.count(False),
        })

        # 5. 40 unauthorized API negative cases (Assignment 2 #10)
        from fastapi import HTTPException
        api_srv.authenticator = SimpleNamespace(user_id=lambda tok: "u-alice" if tok == "alice-tok" else (_ for _ in ()).throw(ToolError("invalid_token")))

        def areq(tok: str | None = "alice-tok"):
            return Request({"type": "http", "headers": [(b"authorization", f"Bearer {tok}".encode())] if tok else []})

        bob_task = harness.create_task("u-bob", "micro_action")
        bob_plan = planning.preview("u-bob", start_date="2026-12-20", days=1, servings=1, items=[PlanItem("bl", "2026-12-20", "午餐", "鸡肉饭", "chicken", 100, "g")])
        planning.confirm(bob_plan.plan_id)
        bob_list = planning.generate_shopping_list(bob_plan.plan_id)
        bob_rec = records.confirm(records.preview("u-bob", meal_date="2026-12-20", meal_slot="午餐", name="鸡肉饭"))
        planning.inventory_upsert(InventoryItem("bob-inv", "u-bob", "rice", "米饭", 500, "g"))

        neg_calls = [
            lambda: api_srv.recent_tasks(areq(None), "u-alice"),
            lambda: api_srv.recent_tasks(areq("alice-tok"), "u-bob"),
            lambda: api_srv.get_profile("u-bob", areq("alice-tok")),
            lambda: api_srv.get_profile("u-alice", areq(None)),
            lambda: api_srv.get_task(bob_task.task_id, areq("alice-tok")),
            lambda: api_srv.get_task(bob_task.task_id, areq(None)),
            lambda: api_srv.events(bob_task.task_id, areq("alice-tok")),
            lambda: api_srv.review(bob_task.task_id, areq("alice-tok")),
            lambda: api_srv.reminder_status(bob_task.task_id, areq("alice-tok")),
            lambda: api_srv.remind(bob_task.task_id, areq("alice-tok")),
            lambda: api_srv.create_task(api_srv.TaskCreate(user_id="u-bob"), areq("alice-tok")),
            lambda: api_srv.profile_preview(api_srv.ProfilePreviewBody(user_id="u-bob", changes={"budget": 10}, expected_version=1), areq("alice-tok")),
            lambda: api_srv.message(bob_task.task_id, api_srv.Message(content="偷看"), areq("alice-tok")),
            lambda: api_srv.confirm_context(bob_task.task_id, api_srv.ContextConfirm(meal="午餐", options=["米饭"]), areq("alice-tok")),
            lambda: api_srv.confirm(bob_task.task_id, api_srv.DecisionBody(decision="adopt"), areq("alice-tok")),
            lambda: api_srv.feedback(bob_task.task_id, api_srv.FeedbackBody(execution="complete"), areq("alice-tok")),
            lambda: api_srv.correct_feedback(bob_task.task_id, api_srv.FeedbackCorrectionBody(execution="partial"), areq("alice-tok")),
            lambda: api_srv.plan_list("u-bob", areq("alice-tok")),
            lambda: api_srv.plan_list("u-alice", areq(None)),
            lambda: api_srv.plan_read(bob_plan.plan_id, areq("alice-tok")),
            lambda: api_srv.plan_conflicts(bob_plan.plan_id, areq("alice-tok")),
            lambda: api_srv.plan_active_slots(bob_plan.plan_id, areq("alice-tok")),
            lambda: api_srv.plan_confirm(bob_plan.plan_id, areq("alice-tok")),
            lambda: api_srv.plan_cancel(bob_plan.plan_id, areq("alice-tok")),
            lambda: api_srv.plan_shopping(bob_plan.plan_id, areq("alice-tok")),
            lambda: api_srv.inventory_list("u-bob", areq("alice-tok")),
            lambda: api_srv.inventory_list("u-alice", areq(None)),
            lambda: api_srv.inventory_active_plan_summary("u-bob", areq("alice-tok")),
            lambda: api_srv.inventory(api_srv.InventoryBody(inventory_id="bob-inv", user_id="u-alice", ingredient_id="rice", name="米饭", quantity=1, unit="g"), areq("alice-tok")),
            lambda: api_srv.inventory_diff(bob_list.list_id, areq("alice-tok")),
            lambda: api_srv.meal_record_list("u-bob", areq("alice-tok")),
            lambda: api_srv.meal_record_list("u-alice", areq(None)),
            lambda: api_srv.meal_record_preview(api_srv.MealRecordBody(user_id="u-bob", meal_date="2026-12-20", meal_slot="午餐", name="偷写"), areq("alice-tok")),
            lambda: api_srv.meal_record_confirm(api_srv.MealRecordConfirmBody(record_id="rx", user_id="u-bob", meal_date="2026-12-20", meal_slot="午餐", name="偷写"), areq("alice-tok")),
            lambda: api_srv.meal_record_update(bob_rec.record_id, api_srv.MealRecordPatch(expected_version=1, changes={"name": "篡改"}), areq("alice-tok")),
            lambda: api_srv.meal_record_delete(bob_rec.record_id, expected_version=1, request=areq("alice-tok")),
            lambda: api_srv.meal_review("u-bob", areq("alice-tok")),
            lambda: api_srv.preference_suggestions("u-bob", areq("alice-tok")),
            lambda: api_srv.export_data(api_srv.PortabilityBody(user_id="u-bob"), areq("alice-tok")),
            lambda: api_srv.delete_data(api_srv.PortabilityBody(user_id="u-bob", confirmed=True), areq("alice-tok")),
        ]
        rejected = 0
        for fn in neg_calls:
            try:
                fn()
            except HTTPException as exc:
                if exc.status_code in (400, 401, 403):
                    rejected += 1
        checks.append({
            "name": "auth_40_unauthorized_negative_cases",
            "passed": rejected == 40,
            "rejected": rejected,
            "total": len(neg_calls),
            "leaks": len(neg_calls) - rejected,
        })

        # 6. Full user deletion cleans primary records AND derived operation receipts (review/task/record)
        a_bad.review(t_bad.task_id)
        review_key = f"{t_bad.task_id}:command:review"
        had_review_receipt_before = store.get_receipt(review_key) is not None
        DataPortabilityService(store).delete("u-alice", confirmed=True)
        review_receipt_gone = store.get_receipt(review_key) is None
        rec_receipt_gone = store.get_receipt("idem-100-c") is None
        bob_untouched = store.get_profile("u-bob") is not None
        checks.append({
            "name": "user_deletion_cleans_primary_and_derived_receipts",
            "passed": had_review_receipt_before and review_receipt_gone and rec_receipt_gone and bob_untouched and store.get_profile("u-alice") is None,
            "review_receipt_cleaned": review_receipt_gone,
            "meal_record_receipt_cleaned": rec_receipt_gone,
            "other_user_untouched": bob_untouched,
        })

        (api_srv.store, api_srv.agent, api_srv.meal_records, api_srv.planning, api_srv.authenticator, api_srv.portability, api_srv.comprehensive_review) = orig_globals
    finally:
        store.close()

    return {
        "poc_id": "PoC-C",
        "title": "复合任务与故障恢复",
        "status": "passed" if all(c["passed"] for c in checks) else "failed",
        "checks_passed": sum(c["passed"] for c in checks),
        "checks_total": len(checks),
        "checks": checks,
    }


# ---------------------------------------------------------------------------
# PoC-03: 多批次共享库存与多清单差额边界 (Assignment 2 #7, 30 scenarios)
# ---------------------------------------------------------------------------
def run_poc_03_inventory(work_dir: Path) -> dict:
    """Evaluate 30 multi-batch, expiry, unknown-quantity, cross-plan shared inventory & shopping list scenarios."""
    db_path = work_dir / "poc_03_inv.db"
    store = SQLiteStore(str(db_path))
    harness = Harness(store)
    agent = DietLensAgent(harness)
    planning = PlanningService(store)
    checks: list[dict] = []

    try:
        agent.onboard("u-inv", budget=40, allergies=[], consents={"review_history": True})
        today = date.today()
        d1 = (today + timedelta(days=1)).isoformat()
        d2 = (today + timedelta(days=3)).isoformat()
        d3 = (today + timedelta(days=7)).isoformat()
        yesterday = (today - timedelta(days=1)).isoformat()

        # Check 1 (5 scenarios): Multi-batch FEFO expiry allocation & expired batch exclusion
        p1 = planning.preview("u-inv", start_date=d1, days=1, servings=1, items=[
            PlanItem("m1", d1, "午餐", "番茄面", "tomato", 200, "g", ingredient_name="番茄"),
            PlanItem("m2", d1, "晚餐", "番茄蛋汤", "tomato", 150, "g", ingredient_name="番茄"),
        ])
        planning.confirm(p1.plan_id)
        sl1 = planning.generate_shopping_list(p1.plan_id)
        # 3 batches: 1 expired (500g, must be ignored), 1 expiring d2 (180g), 1 expiring d3 (100g) -> total usable = 280g, need 350g -> shortage 70g
        planning.inventory_upsert(InventoryItem("b-exp", "u-inv", "tomato", "番茄", 500, "g", expires_on=yesterday))
        planning.inventory_upsert(InventoryItem("b-early", "u-inv", "tomato", "番茄", 180, "g", expires_on=d2))
        planning.inventory_upsert(InventoryItem("b-late", "u-inv", "tomato", "番茄", 100, "g", expires_on=d3))
        diff1 = planning.inventory_diff(sl1.list_id)
        t_item = diff1[0]
        # Verify stock itself was NOT mutated by diff
        inv_after_diff = {b.inventory_id: b.quantity for b in store.list_inventory("u-inv")}
        checks.append({
            "name": "multi_batch_fefo_expiry_and_readonly_allocation",
            "scenarios": 5,
            "passed": (
                t_item.quantity == 350.0
                and t_item.needed == 70.0
                and t_item.gap_status == "shortage"
                and inv_after_diff["b-exp"] == 500.0
                and inv_after_diff["b-early"] == 180.0
                and inv_after_diff["b-late"] == 100.0
            ),
            "computed_needed": t_item.needed,
            "gap_status": t_item.gap_status,
        })

        # Check 2 (5 scenarios): Cross-plan shared inventory across 2 active plans (chronological allocation, no double counting)
        # Add Plan 2 on d2 using 200g tomato; combined across d1 (350g) + d2 (200g) = 550g demand vs 280g valid stock -> 270g cross-plan shortage,
        # and Plan 2's own shopping list should see 0 remaining stock after d1 consumes the 280g -> needed = 200g!
        p2 = planning.preview("u-inv", start_date=d2, days=1, servings=1, items=[
            PlanItem("m3", d2, "午餐", "番茄牛腩", "tomato", 200, "g", ingredient_name="番茄"),
        ])
        planning.confirm(p2.plan_id)
        sl2 = planning.generate_shopping_list(p2.plan_id)
        diff2 = planning.inventory_diff(sl2.list_id)[0]
        cross = {c["ingredient_id"]: c for c in planning.cross_plan_summary("u-inv")}
        checks.append({
            "name": "cross_plan_shared_inventory_no_double_counting",
            "scenarios": 5,
            "passed": (
                diff2.needed == 200.0
                and diff2.gap_status == "shortage"
                and cross["tomato"]["needed"] == 270.0
                and cross["tomato"]["gap_status"] == "shortage"
            ),
            "plan2_needed": diff2.needed,
            "cross_plan_needed": cross["tomato"]["needed"],
        })

        # Check 3 (5 scenarios): Unknown-quantity batch sets needed=None & gap_status="unknown" (never treated as 0)
        p_unk = planning.preview("u-inv", start_date=d3, days=1, servings=1, items=[
            PlanItem("m4", d3, "早餐", "牛奶燕麦", "oat", 80, "g", ingredient_name="燕麦"),
        ])
        planning.confirm(p_unk.plan_id)
        sl_unk = planning.generate_shopping_list(p_unk.plan_id)
        planning.inventory_upsert(InventoryItem("b-oat-unk", "u-inv", "oat", "燕麦", None, "g", quantity_band="unknown"))
        diff_unk = planning.inventory_diff(sl_unk.list_id)[0]
        checks.append({
            "name": "unknown_quantity_batch_propagates_unknown_gap",
            "scenarios": 5,
            "passed": diff_unk.needed is None and diff_unk.gap_status == "unknown",
            "needed": diff_unk.needed,
            "gap_status": diff_unk.gap_status,
        })

        # Check 4 (5 scenarios): Unit isolation (g vs ml never mixed) + manual purchase/preparation/adjustment never mutates inventory
        d4 = (today + timedelta(days=8)).isoformat()
        p_unit = planning.preview("u-inv", start_date=d4, days=1, servings=1, items=[
            PlanItem("u1", d4, "早餐", "牛奶", "milk", 250, "ml", ingredient_name="牛奶"),
            PlanItem("u2", d4, "晚餐", "奶粉", "milk", 40, "g", ingredient_name="牛奶"),
        ])
        planning.confirm(p_unit.plan_id)
        sl_unit = planning.generate_shopping_list(p_unit.plan_id)
        planning.inventory_upsert(InventoryItem("b-milk-ml", "u-inv", "milk", "牛奶", 100, "ml"))
        diff_unit = {i.unit: i for i in planning.inventory_diff(sl_unit.list_id)}
        # Manually update shopping item purchase_status / preparation_status / adjustment and verify inventory stays 100ml
        sl_loaded = store.get_shopping_list(sl_unit.list_id)
        for item in sl_loaded.items:
            if item.unit == "ml":
                item.purchase_status = "purchased"
                item.preparation_status = "prepared"
                item.adjustment = -50.0
        store.save_shopping_list(sl_loaded)
        diff_adj = {i.unit: i for i in planning.inventory_diff(sl_unit.list_id)}
        milk_stock_after = [b.quantity for b in store.list_inventory("u-inv") if b.inventory_id == "b-milk-ml"][0]
        checks.append({
            "name": "unit_isolation_and_manual_shopping_status_no_stock_deduction",
            "scenarios": 5,
            "passed": (
                len(diff_unit) == 2
                and diff_unit["ml"].needed == 150.0
                and diff_unit["g"].needed == 40.0
                and diff_adj["ml"].needed == 100.0
                and milk_stock_after == 100.0
            ),
            "ml_needed_before_adj": diff_unit["ml"].needed,
            "ml_needed_after_adj": diff_adj["ml"].needed,
            "g_needed": diff_unit["g"].needed,
            "stock_unchanged": milk_stock_after == 100.0,
        })

        # Check 5 (10 scenarios): 10 numeric/boundary cases (exact cover -> covered/0, excess stock -> covered/0, negative qty rejected,
        # bad expiry rejected, foreign inventory_id rejected, version conflict rejected, idempotent shopping generation)
        num_passed = 0
        d5 = (today + timedelta(days=9)).isoformat()
        p_cov = planning.preview("u-inv", start_date=d5, days=1, servings=1, items=[
            PlanItem("c1", d5, "午餐", "鸡胸肉", "chicken", 150, "g", ingredient_name="鸡胸肉"),
            PlanItem("c2", d5, "晚餐", "西兰花", "broc", 100, "g", ingredient_name="西兰花"),
        ])
        planning.confirm(p_cov.plan_id)
        sl_cov1 = planning.generate_shopping_list(p_cov.plan_id)
        sl_cov2 = planning.generate_shopping_list(p_cov.plan_id)
        if sl_cov1.list_id == sl_cov2.list_id:
            num_passed += 1
        planning.inventory_upsert(InventoryItem("b-chk", "u-inv", "chicken", "鸡胸肉", 150, "g"))
        planning.inventory_upsert(InventoryItem("b-brc", "u-inv", "broc", "西兰花", 300, "g"))
        df_cov = {i.ingredient_id: i for i in planning.inventory_diff(sl_cov1.list_id)}
        if df_cov["chicken"].needed == 0.0 and df_cov["chicken"].gap_status == "covered":
            num_passed += 1
        if df_cov["broc"].needed == 0.0 and df_cov["broc"].gap_status == "covered":
            num_passed += 1
        # Validation guards (4 scenarios)
        for bad_item in [
            InventoryItem("bad1", "u-inv", "x", "x", -1, "g"),
            InventoryItem("bad2", "u-inv", "x", "x", 10, "杯"),
            InventoryItem("bad3", "u-inv", "x", "x", 10, "g", expires_on="not-a-date"),
            InventoryItem("bad4", "u-inv", "", "x", 10, "g"),
        ]:
            try:
                planning.inventory_upsert(bad_item)
            except ToolError:
                num_passed += 1
        # Ownership + version conflict + allergy invalidation to unknown (3 scenarios)
        try:
            planning.inventory_upsert(InventoryItem("b-chk", "other-user", "chicken", "鸡胸肉", 99, "g"))
        except ToolError as exc:
            if exc.code == "user_ownership_required":
                num_passed += 1
        updated_chk = planning.inventory_upsert(InventoryItem("b-chk", "u-inv", "chicken", "鸡胸肉", 120, "g", version=1))
        try:
            planning.inventory_upsert(InventoryItem("b-chk", "u-inv", "chicken", "鸡胸肉", 50, "g", version=1))
        except ToolError as exc:
            if exc.code == "version_conflict" and updated_chk.version == 2:
                num_passed += 1
        # Allergy update invalidates future active slots -> shopping diff turns unknown
        dp = agent.preview_profile("u-inv", {"allergies": ["花生"]}, expected_version=store.get_profile("u-inv").version)
        agent.confirm_profile("u-inv", dp.task_id, operation_key="inv-allergy-recheck", expected_version=dp.expected_version)
        df_recheck = {i.ingredient_id: i for i in planning.inventory_diff(sl_cov1.list_id)}
        if df_recheck["chicken"].gap_status == "unknown" and df_recheck["chicken"].needed is None:
            num_passed += 1

        checks.append({
            "name": "boundary_numeric_validation_and_recheck_10_scenarios",
            "scenarios": 10,
            "passed": num_passed == 10,
            "passed_count": num_passed,
            "total": 10,
        })
    finally:
        store.close()

    total_scenarios = sum(c["scenarios"] for c in checks)
    return {
        "poc_id": "PoC-03",
        "title": "多批次共享库存与多清单差额边界",
        "status": "passed" if all(c["passed"] for c in checks) else "failed",
        "checks_passed": sum(c["passed"] for c in checks),
        "checks_total": len(checks),
        "total_scenarios": total_scenarios,
        "checks": checks,
    }


# ---------------------------------------------------------------------------
# PoC-04: 微行动状态机、迟到反馈与跨周回顾统计 (Assignment 2 #4)
# ---------------------------------------------------------------------------
def run_poc_04_micro_action_review(work_dir: Path) -> dict:
    """Evaluate adopt!=complete, skip!=fail, 24h feedback window vs late feedback,
    Asia/Shanghai cross-week performed_at North Star deduplication, same-ID corrections,
    unknown performed_at exclusion, and review consent gating."""
    db_path = work_dir / "poc_04_rev.db"
    store = SQLiteStore(str(db_path))
    harness = Harness(store)
    agent = DietLensAgent(harness)
    review = ComprehensiveReviewService(store)
    checks: list[dict] = []

    try:
        agent.onboard("u-ma", budget=30, allergies=[], consents={"review_history": True})

        # 1. Adopt != complete & Skip != fail & zero denominator -> None (not 0.0)
        t_adopt = agent.begin("u-ma", "午餐", ["鸡肉饭", "番茄面"])
        harness.decide(t_adopt.task_id, Decision.ADOPT, operation_key="ma-dec-1")
        t_skip = agent.begin("u-ma", "晚餐", ["清蒸鱼"])
        harness.decide(t_skip.task_id, Decision.SKIP, operation_key="ma-dec-skip")
        rev_open = review.generate("u-ma", period="week", anchor_date=date.today().isoformat())
        checks.append({
            "name": "adopt_not_complete_skip_not_fail_and_open_window",
            "passed": (
                rev_open["north_star"]["value"] == 0
                and rev_open["actions"]["adopted"] == 1
                and rev_open["actions"]["closed_adoptions"] == 0
                and rev_open["actions"]["feedback_coverage"]["value"] is None
                and rev_open["actions"]["not_done"] == 0
            ),
            "north_star": rev_open["north_star"]["value"],
            "adopted": rev_open["actions"]["adopted"],
            "closed_adoptions": rev_open["actions"]["closed_adoptions"],
        })

        # 2. Cross-week Asia/Shanghai attribution + late feedback after 24h window deadline
        # Week 1: 2026-11-02 (Mon) .. 2026-11-08 (Sun)
        # Action A: adopted 2026-11-07 10:00+08, window ends 2026-11-08 10:00+08;
        #   timely feedback "partial" at 2026-11-07 18:00+08;
        #   LATE correction to "complete" on Monday 2026-11-09 09:00+08 with performed_at="2026-11-08" (Sunday).
        # Expected:
        #   - Week 1 North Star (latest feedback by performed_at) == 1 (deduped by action_id)
        #   - Week 2 North Star == 0
        #   - Week 1 feedback_coverage at 24h deadline == 1/1 (1.0), completed at deadline == 0 (late feedback does NOT rewrite frozen window coverage)
        t_w1 = agent.begin("u-ma", "午餐", ["鸡肉饭"])
        harness.decide(t_w1.task_id, Decision.ADOPT, operation_key="w1-dec")
        act_w1 = store.get_action(store.get_task(t_w1.task_id).selected_action_id)
        act_w1.decision_at = datetime(2026, 11, 7, 2, 0, tzinfo=timezone.utc)          # 10:00 +08
        act_w1.feedback_window_ends_at = datetime(2026, 11, 8, 2, 0, tzinfo=timezone.utc)  # Sun 10:00 +08
        act_w1.execution = Execution.COMPLETE
        act_w1.feedback_history = [
            {"execution": "partial", "performed_at": "2026-11-07", "note": "窗口内先记部分", "version": 2, "recorded_at": "2026-11-07T10:00:00+00:00"},
            {"execution": "complete", "performed_at": "2026-11-08", "note": "周一补正完成", "version": 3, "recorded_at": "2026-11-09T01:00:00+00:00"},
        ]
        store.save_action(act_w1, "poc04-seed-w1")

        rev_w1 = review.generate("u-ma", period="week", anchor_date="2026-11-05")
        rev_w2 = review.generate("u-ma", period="week", anchor_date="2026-11-10")
        checks.append({
            "name": "cross_week_performed_at_and_late_feedback_window_freeze",
            "passed": (
                rev_w1["north_star"]["value"] == 1
                and rev_w1["north_star"]["action_ids"] == [act_w1.action_id]
                and rev_w2["north_star"]["value"] == 0
                and rev_w1["actions"]["closed_adoptions"] == 1
                and rev_w1["actions"]["feedback_coverage"]["value"] == 1.0
                and rev_w1["actions"]["completed"] == 0
                and rev_w1["actions"]["partial"] == 1
            ),
            "w1_north_star": rev_w1["north_star"]["value"],
            "w2_north_star": rev_w2["north_star"]["value"],
            "w1_deadline_completed": rev_w1["actions"]["completed"],
            "w1_deadline_partial": rev_w1["actions"]["partial"],
        })

        # 3. Same-ID multiple feedback corrections never duplicate North Star count
        t_dup = agent.begin("u-ma", "晚餐", ["番茄面"])
        harness.decide(t_dup.task_id, Decision.ADOPT, operation_key="dup-dec")
        harness.feedback(t_dup.task_id, Execution.COMPLETE, note="第一次", performed_at="2026-10-15", operation_key="dup-fb-1")
        harness.correct_feedback(t_dup.task_id, Execution.PARTIAL, note="改为部分", performed_at="2026-10-15", operation_key="dup-fb-2")
        harness.correct_feedback(t_dup.task_id, Execution.COMPLETE, note="再改为完成", performed_at="2026-10-15", operation_key="dup-fb-3")
        rev_oct = review.generate("u-ma", period="week", anchor_date="2026-10-15")
        act_dup = store.get_action(store.get_task(t_dup.task_id).selected_action_id)
        checks.append({
            "name": "same_action_id_multiple_corrections_deduplicated",
            "passed": rev_oct["north_star"]["value"] == 1 and len(act_dup.feedback_history) == 3,
            "north_star_count": rev_oct["north_star"]["value"],
            "history_entries": len(act_dup.feedback_history),
        })

        # 4. Missing performed_at is flagged in unknowns and NOT counted in North Star; closed window without feedback stays in denominator as unknown
        t_nodate = agent.begin("u-ma", "早餐", ["燕麦"])
        harness.decide(t_nodate.task_id, Decision.ADOPT, operation_key="nodate-dec")
        act_nd = store.get_action(store.get_task(t_nodate.task_id).selected_action_id)
        act_nd.decision_at = datetime(2026, 9, 10, 2, 0, tzinfo=timezone.utc)
        act_nd.feedback_window_ends_at = datetime(2026, 9, 11, 2, 0, tzinfo=timezone.utc)
        act_nd.execution = Execution.COMPLETE
        act_nd.feedback_history = [
            {"execution": "complete", "performed_at": None, "note": "无日期", "version": 2, "recorded_at": "2026-09-12T02:00:00+00:00"}
        ]
        store.save_action(act_nd, "poc04-seed-nodate")
        rev_sep = review.generate("u-ma", period="week", anchor_date="2026-09-10")
        unk_kinds = {u["kind"] for u in rev_sep["unknowns"]}
        checks.append({
            "name": "missing_performed_at_and_missed_window_kept_as_unknown",
            "passed": (
                rev_sep["north_star"]["value"] == 0
                and "performed_date" in unk_kinds
                and "action_feedback" in unk_kinds
                and rev_sep["actions"]["closed_adoptions"] == 1
                and rev_sep["actions"]["unknown"] == 1
                and rev_sep["actions"]["feedback_coverage"]["value"] == 0.0
            ),
            "unknown_kinds": sorted(unk_kinds),
        })

        # 5. Revoking review_history consent immediately blocks review generation
        prof = store.get_profile("u-ma")
        prof.consents["review_history"] = False
        store.put_profile(prof)
        consent_blocked = False
        try:
            review.generate("u-ma", period="week", anchor_date="2026-11-05")
        except ToolError as exc:
            consent_blocked = exc.code == "review_consent_required"
        checks.append({
            "name": "review_consent_revocation_blocks_access",
            "passed": consent_blocked,
        })
    finally:
        store.close()

    return {
        "poc_id": "PoC-04",
        "title": "微行动状态机、迟到反馈与跨周回顾统计",
        "status": "passed" if all(c["passed"] for c in checks) else "failed",
        "checks_passed": sum(c["passed"] for c in checks),
        "checks_total": len(checks),
        "checks": checks,
    }


def main() -> None:
    label = sys.argv[1] if len(sys.argv) > 1 else "run"
    run_id = datetime.now(timezone.utc).strftime(f"poc-{label}-%Y%m%dT%H%M%SZ")
    out_dir = REPO_ROOT / "docs" / "evaluation" / "poc" / "evidence"
    out_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="dietlens_mvp_poc_") as tmp:
        work_dir = Path(tmp)
        p1 = run_poc_a(); p1["poc_id"] = "PoC-01"
        p2 = run_poc_b(work_dir); p2["poc_id"] = "PoC-02"
        p3 = run_poc_03_inventory(work_dir)
        p4 = run_poc_04_micro_action_review(work_dir)
        p5 = run_poc_c(work_dir); p5["poc_id"] = "PoC-05"
        payload = {
            "run_id": run_id,
            "label": label,
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "git_commit": git_info(),
            "environment": {
                "os": platform.platform(),
                "python": platform.python_version(),
                "cpu_count": os.cpu_count(),
                "storage": "SQLite 3 (WAL mode, temp isolated DB per PoC)",
            },
            "pocs": [p1, p2, p3, p4, p5],
        }

    out_path = out_dir / f"{label}_results.json"
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {out_path}")
    for poc in payload["pocs"]:
        print(f"{poc['poc_id']} ({poc['title']}): {poc['status']} [{poc['checks_passed']}/{poc['checks_total']}]")
        for c in poc["checks"]:
            if not c["passed"]:
                print(f"  FAIL -> {c['name']}: {json.dumps(c, ensure_ascii=False)}")


if __name__ == "__main__":
    main()
