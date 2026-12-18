from __future__ import annotations

import hashlib
import re
from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone
from typing import Callable

from .food import _contains_term, _terms
from .models import Action, Context, Decision, Event, Execution, Profile
from .repository import Repository
from .memory import classify_reason, minutes, rank_options, REASONS
from .errors import ToolError

FEEDBACK_WINDOW = timedelta(hours=24)


def build_context(store: Repository, user_id: str, meal: str, options: list[str]) -> Context:
    profile = store.get_profile(user_id)
    if not profile:
        # The user may describe a meal before choosing profile preferences.
        # Keep the task, but mark allergy status unknown so no recommendation can pass.
        profile = Profile(user_id=user_id, version=0)
    return Context(user_id, meal, options, None, profile.allergies, profile.dislikes, profile_version=profile.version, allergies_confirmed="allergies" in profile.confirmed_fields, hard_avoids=profile.hard_avoids)


def _contains(text: str, terms: list[str]) -> bool:
    normalized = _terms(terms)
    if not normalized:
        return False
    return _contains_term(text, normalized)


def filter_options(context: Context) -> list[str]:
    if not context.allergies_confirmed:
        return []
    safe = []
    for option in context.options:
        if _contains(option, context.allergies + context.hard_avoids):
            continue
        safe.append(option)
    return safe


def _addon_conflicts(dimension: str, hard_constraints: list[str]) -> bool:
    """PoC-A fix: Newly introduced foods in micro-action copy must respect hard constraints."""
    if not hard_constraints:
        return False
    introduced = {
        "substitution": "无糖饮料 白水",
        "add_on": "蔬菜 水果",
        "sequence": "蔬菜 菜 主食",
        "timing": "",
    }.get(dimension, "")
    return _contains(introduced, hard_constraints)


def _preference_score(option: str, profile: Profile | None, flavor: str | None = None) -> int:
    if profile is None:
        return 0
    cuisine_hints = {
        "chinese": ("中餐", "家常", "川菜", "粤菜", "鲁菜", "湘菜", "苏菜", "浙菜", "闽菜", "徽菜"),
        "home_style": ("家常",), "chuan": ("川", "麻辣", "水煮"),
        "yue": ("粤", "烧腊", "煲"), "lu": ("鲁", "葱烧"),
        "su": ("苏", "淮扬"), "zhe": ("浙", "杭"), "min": ("闽", "沙茶"),
        "xiang": ("湘", "剁椒"), "hui": ("徽", "臭鳜鱼"),
        "western": ("意面", "披萨", "汉堡", "牛排", "沙拉"),
        "japanese": ("日式", "寿司", "拉面", "天妇罗", "鳗鱼"),
        "korean": ("韩式", "泡菜", "拌饭", "烤肉"),
        "southeast_asian": ("泰式", "越南", "咖喱", "冬阴功"),
    }
    flavor_hints = {
        "light": ("清淡", "少油", "清蒸", "白灼"),
        "savory": ("咸香", "酱香", "卤香"),
        "sour": ("番茄", "酸汤", "柠檬", "醋"),
        "spicy": ("辣", "麻辣", "剁椒", "香辣"),
        "sweet": ("甜", "蜜汁", "糖醋"),
    }
    cuisine_score = sum(
        any(term in option for term in cuisine_hints.get(value, ()))
        for value in profile.cuisine_preferences
    )
    flavor_score = sum(
        any(term in option for term in flavor_hints.get(value, ()))
        for value in profile.flavor_preferences
    )
    if flavor:
        flavor_score = 5 if any(term in option for term in flavor_hints[flavor]) else 0
    return cuisine_score + flavor_score - (10 if _contains(option, profile.dislikes) else 0)


def _price(option: str) -> float | None:
    # Accept only explicitly quoted prices; quantities and serving counts are not prices.
    match = re.search(r"[¥￥]\s*(\d+(?:\.\d+)?)|(\d+(?:\.\d+)?)\s*元", option)
    return float(match.group(1) or match.group(2)) if match else None


def generate_actions(context: Context, options: list[str], prior_actions: list[Action] | None = None,
                     profile: Profile | None = None) -> list[Action]:
    if not options:
        return []
    prior_actions = prior_actions or []
    hard_constraints = [*context.allergies, *context.hard_avoids]
    prices = {option: _price(option) for option in options}
    if context.budget is not None:
        options = [opt for opt in prices if prices[opt] is None or prices[opt] <= context.budget]
        if not options:
            return []
    options = sorted(dict.fromkeys(options), key=lambda option: (
        context.budget is not None and prices[option] is None, -_preference_score(option, profile, context.flavor)))
    if context.time_limit is not None:
        options = [o for o in options if minutes(o) is None or minutes(o) <= context.time_limit]
    options = rank_options(context, options, prior_actions, prices)
    dimension_order = ("substitution", "add_on", "sequence", "timing")
    if profile and set(profile.dining_habits) & {"takeout", "cafeteria", "eat_out"}:
        dimension_order = ("substitution", "timing", "add_on", "sequence")
    elif profile and "home_cooking" in profile.dining_habits:
        dimension_order = ("add_on", "sequence", "substitution", "timing")
    if profile and (profile.eating_pace == "rush" or profile.goal == "吃慢一点"):
        dimension_order = ("timing", "substitution", "add_on", "sequence")
    if profile and profile.goal == "多吃蔬菜":
        dimension_order = ("add_on", "sequence", "substitution", "timing")
    if profile and profile.goal == "少喝甜饮":
        dimension_order = ("substitution", "timing", "add_on", "sequence")
    if context.focus:
        dimension_order = (context.focus,) + tuple(d for d in dimension_order if d != context.focus)
    elif context.priority == "convenience":
        dimension_order = ("timing", "substitution", "add_on", "sequence")
    elif context.priority == "taste":
        dimension_order = ("substitution", "add_on", "sequence", "timing")
    dimensions = tuple(d for d in dimension_order if not _addon_conflicts(d, hard_constraints)) or ("timing",)
    used_dimensions = {a.dimension for a in prior_actions if a.context and a.context.meal == context.meal}
    dimension = next((item for item in dimensions if item not in used_dimensions), dimensions[0])
    if context.priority == "convenience" or context.focus:
        dimension = dimensions[0]
    copy = {
        "substitution": ("配白水或无糖饮料。", "如果本来要点甜饮，可以只换饮料。", "换饮品"),
        "add_on": ("再添一份蔬菜。", "有现成的小菜就用现成的。", "添一道菜"),
        "sequence": ("先吃几口菜，再吃主食。", "用盘里已有的菜就行。", "换个顺序"),
        "timing": ("前几口慢慢吃。", "不用另外点菜或准备食材。", "放慢节奏"),
    }
    # Keep both candidates in the task so a user can reveal the alternative without a new request.
    actions = []
    for index, option in enumerate(options[:2]):
        kind = dimension if context.focus else dimensions[(dimensions.index(dimension) + index) % len(dimensions)]
        step, reason, effort = copy[kind]
        if not context.coaching:
            kind, step, reason, effort = "choice", "", "", ""
        if context.time_limit is not None and minutes(option) is None:
            reason = "出餐时间还不清楚。" + reason
        if context.budget is not None and prices[option] is None:
            reason = "这道菜没标价，点之前先确认价格。" + reason
        if _preference_score(option, profile, context.flavor) > 0:
            reason = "按你喜欢的口味和菜系，先挑了这道。" + reason
        actions.append(Action(
            action_id=f"act-{hashlib.sha1(f'{context.user_id}|{context.meal}|{option}'.encode()).hexdigest()[:10]}",
            user_id=context.user_id, context=context, cue=context.meal,
            behavior=f"选择{option}" + (f"，{step}" if step else ""), option=option,
            effort=effort, rationale=reason, dimension=kind,
        ))
    return actions


def save_decision(store: Repository, action: Action, decision: Decision, task_id: str) -> Action:
    action.task_id = task_id
    if decision == Decision.ADOPT:
        action.decision = Decision.ADOPT
        action.execution = None
        action.decision_at = datetime.now(timezone.utc)
        action.feedback_window_ends_at = action.decision_at + FEEDBACK_WINDOW
    elif decision == Decision.SKIP:
        action.decision = Decision.SKIP
        action.execution = None
        action.decision_at = datetime.now(timezone.utc)
        action.feedback_window_ends_at = None
    else:
        raise ToolError("unsupported_decision")
    return store.save_action(action, f"{task_id}:decision:{action.action_id}:{decision.value}")


def save_feedback(store: Repository, action_id: str, execution: Execution, task_id: str, note: str = "",
                  performed_at: date | str | None = None, reason: str | None = None) -> Action:
    if reason is not None and reason not in REASONS:
        raise ToolError("invalid_feedback_reason")
    action = store.get_action(action_id)
    if not action or action.decision != Decision.ADOPT:
        raise ToolError("action_not_adopted")
    performed_date = date.fromisoformat(performed_at) if isinstance(performed_at, str) else performed_at
    action.feedback_history = [*action.feedback_history, {
        "execution": execution.value,
        "performed_at": performed_date.isoformat() if performed_date else None,
        "note": note.strip()[:1000],
        "reason": reason or classify_reason(note),
        "version": action.action_version + 1,
        "recorded_at": datetime.now(timezone.utc).isoformat(),
    }]
    action.execution = execution
    # Legacy rows may carry a blanket cooldown. Rebuild from the latest evidence.
    action.cooldown_until = None
    action.action_version += 1
    return store.save_action(action, f"{task_id}:feedback:{action_id}:{action.action_version}")


def review(store: Repository, user_id: str) -> dict:
    profile = store.get_profile(user_id)
    if profile is None or not profile.consents.get("review_history", False):
        raise ToolError("review_consent_required")
    actions = [a for a in store.list_actions(user_id) if a.user_id == user_id]
    adopted = [a for a in actions if a.decision == Decision.ADOPT]
    completed = [a for a in adopted if a.execution == Execution.COMPLETE]
    feedback = [a for a in adopted if a.execution in {Execution.COMPLETE, Execution.PARTIAL, Execution.NOT_DONE}]
    revision = hashlib.sha1("|".join(f"{a.action_id}:{a.action_version}:{a.execution.value if a.execution else ''}" for a in actions).encode()).hexdigest()
    return {
        "adopted": len(adopted),
        "completed": len(completed),
        "feedback_coverage": (len(feedback) / len(adopted) if adopted else None),
        "revision": revision,
        "actions": [asdict(a) for a in actions],
    }
