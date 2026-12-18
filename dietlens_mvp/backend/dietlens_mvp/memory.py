"""Evidence is a projection of the latest user report, never a permanent food ban."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import re

from .models import Decision, Execution

REASONS = ("unknown", "queue", "social", "transient", "salty", "dislike")


def chosen(action):
    if action.option:
        return action.option
    # Pre-upgrade rows stored the selected dish in the displayed action.
    return max((o for o in action.context.options if action.behavior.startswith("选择" + o)),
               key=len, default=action.behavior)


def food_key(option):
    return re.sub(r"(?:[¥￥]\s*\d+(?:\.\d+)?|\d+(?:\.\d+)?\s*(?:元|分钟)|[约需\s()（）])", "", option)


def minutes(option):
    match = re.search(r"(\d+)\s*分钟", option)
    return int(match[1]) if match else None


def classify_reason(note):
    if re.search("聚餐|同事拉|聚会|聚了餐", note):
        return "social"
    if re.search("太咸|酱.*咸|少放酱", note):
        return "salty"
    if re.search("临时不想|突然不想|今天.*不想|没胃口", note):
        return "transient"
    if re.search("排(了.*)?队|排队|赶时间|来不及|等太久|出餐慢|赶着开会", note):
        return "queue"
    if re.search("不喜欢|讨厌|太柴|发柴|不爱吃", note):
        return "dislike"
    return "unknown"


def evidence(actions, now):
    groups = defaultdict(list)
    for a in actions:
        if a.decision != Decision.ADOPT or not a.feedback_history:
            continue
        when = a.decision_at or a.created_at
        if not timedelta() <= now - when < timedelta(days=14):
            continue
        entry = a.feedback_history[-1]
        reason = entry.get("reason") or classify_reason(entry.get("note", ""))
        if a.execution not in (Execution.PARTIAL, Execution.NOT_DONE):
            reason = "unknown"
        if reason == "queue" and now - when >= timedelta(days=2):
            reason = "unknown"
        groups[(a.context.meal, food_key(chosen(a)))].append((when, reason, a))
    for rows in groups.values():
        rows.sort(key=lambda row: row[0])
    return groups


def rank_options(context, options, actions, prices):
    signals = evidence(actions, datetime.now(timezone.utc))
    barriers = set()
    for o in options:
        rows = signals.get((context.meal, food_key(o)), [])
        if not rows:
            continue
        reason = rows[-1][1]
        same = {when.date() for when, r, _ in rows if r == "dislike"}
        if reason == "queue" and context.priority != "taste" and (
            context.time_limit is not None and context.time_limit <= 30 or context.priority == "convenience"
            or context.priority is None and context.coaching and context.time_limit is None):
            barriers.add(o)
            context.reasons.append(f"上次选{food_key(o)}时排队耽误了时间，这次也留个别的选择。")
        elif reason == "dislike" and len(same) >= 3:
            barriers.add(o)
            context.reasons.append(f"最近有几次没吃惯{food_key(o)}，这回换个口味。")
        elif reason == "salty":
            context.reasons.append(f"上次的{food_key(o)}偏咸，这次可以备注少放酱。")
    def order(o):
        duration = minutes(o)
        return (context.budget is not None and prices[o] is None,
                context.time_limit is not None and duration is None,
                o in barriers,
                duration if context.priority == "convenience" and duration is not None else 999)
    return sorted(options, key=order)
