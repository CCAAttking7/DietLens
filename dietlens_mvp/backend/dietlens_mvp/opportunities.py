"""Lazy time evaluation on page visibility/tick. One visible suggestion at most."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256

from .models import Decision, Task, TaskState
from .errors import ToolError
from .memory import chosen, evidence

LOCAL = timezone(timedelta(hours=8))


def _digest(*parts):
    return sha256(repr(parts).encode()).hexdigest()[:32]


def _ledger(store, uid):
    return store.get_task("touch-" + _digest(uid)) or Task(
        task_id="touch-" + _digest(uid), user_id=uid, task_type="interaction", state=TaskState.DONE)


def inspect(store, uid, at=None):
    at = at or datetime.now(timezone.utc)
    profile = store.get_profile(uid)
    if not profile or not profile.consents.get("reminders"):
        return dict(kind="silent", trace=["未开启站内提醒"])
    entries = _ledger(store, uid).linked_objects
    today = at.astimezone(LOCAL).date()
    seen = {key for key, value in entries.items() if value["outcome"] != "shown"
            or datetime.fromisoformat(value["at"]).astimezone(LOCAL).date() < today}
    recent = sorted(entries.items(), key=lambda row: row[1]["at"], reverse=True)
    ignored = 0
    last_ignored = None
    for key, value in recent:
        if value["outcome"] == "open":
            break
        when = datetime.fromisoformat(value["at"])
        if value["outcome"] == "shown":
            # A visible, unanswered prompt expires at local midnight. Start the
            # quiet period then, so it cannot elapse while awaiting a reply.
            local = when.astimezone(LOCAL)
            when = local.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
        if when <= at:
            last_ignored = last_ignored or when
            ignored += 1
    last_at = datetime.fromisoformat(recent[0][1]["at"]) if recent else None
    if last_ignored and ignored >= 2:
        resume = last_ignored + timedelta(hours=min(24 * 2 ** min(ignored - 2, 3), 168))
        if at < resume:
            return dict(kind="silent", trace=["连续两次未回应，暂停主动提醒"], resume=resume.isoformat())
    if last_at and last_at.astimezone(LOCAL).date() == today and recent[0][0] in seen:
        return dict(kind="silent", trace=["今天已经提醒过了"])
    actions = store.list_actions(uid)
    pool = []
    deferred = False
    for item in store.list_inventory(uid):
        if not item.expires_on or item.quantity == 0:
            continue
        if str(today) <= item.expires_on <= str(today + timedelta(days=1)):
            pool.append(dict(kind="inventory", id=_digest(item.inventory_id, item.version, item.expires_on),
                             text=f"{item.name}标的到期日是{item.expires_on}。", trace=["库存临期"]))
    for action in sorted(actions, key=lambda row: row.created_at, reverse=True):
        if (action.decision != Decision.ADOPT or action.execution is not None or not action.task_id
                or not action.feedback_window_ends_at or at >= action.feedback_window_ends_at):
            continue
        if at < (action.decision_at or action.created_at) + timedelta(hours=2):
            deferred = True
            continue
        pool.append(dict(kind="feedback", task_id=action.task_id, id=_digest(action.action_id, "feedback"),
                         text=f"那顿{chosen(action)}，后来吃上了吗？", trace=["采纳已过两小时，仍在反馈窗口内"]))
    if profile.consents.get("history", True):
        if not profile.guidance_style:
            days = set()
            for task in store.list_tasks(uid):
                if task.linked_objects.get("quick_pick"):
                    picked = datetime.fromisoformat(task.linked_objects["choice_at"])
                    if timedelta() <= at-picked < timedelta(days=14):
                        days.add(picked.astimezone(LOCAL).date())
            if len(days) >= 3:
                pool.append(dict(kind="compact", id=_digest("compact", profile.version),
                                 text="这几次你很快就选好了。以后先看一道，想比较时再展开？",
                                 trace=["近两周有三天快速选择第一道，请用户确认是否希望默认简洁"]))
        for (meal, option), rows in evidence(actions, at).items():
            days = {ts.astimezone(LOCAL).date() for ts, r, _ in rows if r == "dislike"}
            if (len(days) >= 3 and rows[-1][1] == "dislike" and option not in profile.dislikes):
                pool.append(dict(kind="preference", option=option, version=profile.version,
                                 id=_digest("dislike", option, profile.version, [(a.action_id, a.action_version) for _, _, a in rows]),
                                 text=f"最近几次{meal}都没太吃惯{option}。以后少推荐这道菜吗？",
                                 trace=["14 天内有三个不同日期明确说不喜欢", "确认前不会改动档案"]))
    for item in pool:
        if item["id"] in seen:
            continue
        if last_at and last_at.astimezone(LOCAL).date() == today and item["id"] != recent[0][0]:
            continue
        return item
    return dict(kind="defer" if deferred else "silent",
                trace=["刚采纳，稍后再说" if deferred else "目前没有需要提醒的事"])


def acknowledge(harness, uid, key, outcome, at=None):
    store = harness.store
    at = at or datetime.now(timezone.utc)
    with store.transaction():
        ledger = _ledger(store, uid)
        prev = ledger.linked_objects.get(key)
        if prev and prev["outcome"] == outcome:
            return dict(kind="silent", trace=["已处理"])
        item = inspect(store, uid, at)
        if key != item.get("id") or outcome not in {"open", "dismiss", "shown"}:
            raise ToolError("version_conflict")
        if item["kind"] in {"preference", "compact"} and outcome == "open":
            profile = store.get_profile(uid)
            changes = ({"guidance_style": "one_recommendation"} if item["kind"] == "compact"
                       else {"dislikes": [*profile.dislikes, item["option"]]})
            draft = harness.profiles.preview(uid, changes, expected_version=profile.version)
            harness.profiles.confirm(uid, draft.task_id, operation_key=draft.task_id,
                                     expected_version=profile.version)
        ledger.linked_objects[key] = dict(at=at.isoformat(), outcome=outcome, kind=item["kind"])
        store.save_task(ledger)
        harness._event(ledger, "interaction." + outcome, {"id": key, "kind": item["kind"]})
        return dict(kind="silent", trace=["已处理"])
