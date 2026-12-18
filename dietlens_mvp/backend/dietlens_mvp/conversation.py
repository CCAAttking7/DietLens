"""One turn proposes an interaction. Business writes require a separate user command."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from jsonschema import validate, ValidationError
from .cleaning import clean_options
from .memory import chosen, classify_reason, food_key
from .models import Decision
from .model_provider import StubModelProvider
from .errors import ToolError

PROMPT = """你是 DietLens 的中文餐饮搭子。只返回符合 Schema 的 JSON，必填 intent,meal,options,reply,reason，无内容用空串、空数组、unknown。可选字段没值就省略。
「输入」是这一轮原话，结合对话和草稿理解指代；换话题时以新输入为准。不要把上轮建议当成本轮事实。
用户会直接发餐厅名、连锁品牌、菜品、饮料、简称、谐音或中英混写的名字，甚至只发几个字加叹号。
clarify=只说一个名字或意图不清，topic 逐字摘这个名字，reply 简短接住原话，问一句与吃饭相关的问题。比如“山野Lab！”→“是想去山野Lab 吃饭，还是刚从那儿回来？”；“牛肉粉”→“想吃牛肉粉了，还是刚吃完？”不要寒暄、玩梗，不猜门店菜单、营业信息和价格。
chat=闲聊、感受或直接问答。reply 直接回答或共情，不评判、不强拉选餐，不承诺记录。比如用户问某餐厅是什么，不知道就坦白，不要擅自安排一餐。
discuss=在讨论餐厅、聚餐、份量或怎么点，且这一轮没有给出具体选项。reply 用一两句直接给贴合情境的点餐思路。不能在 reply 中推荐具体食物、猜菜单和价格，不问过敏，不填 ideas。用户已说准备去了就不要再问吃完没。
decided=用户已经决定吃什么、点好或正要出发，但还没说吃完了。比如“好，那我去吃炒饭了”“行，就这个吧”“我点好牛肉面了”。不是闲聊，也不是已经吃过。options 仅填最终选择的菜；如果用代词，从草稿中明确指向的菜提取。犹豫、假设、明天的打算、否定或明确不想留下记录都不算 decided。
record=已经吃了或吃完了。options 给实际食物，reply 留空。如果提供了“这顿已选”，用户说“吃完了”“吃好了”也算 record；若最后吃了别的，以实际为准。用户只说没吃或不用记，不得作为 record。若只是分享感受或吐槽，优先 chat。feedback=对先前建议的反馈或纠正，提取原因。
最高优先级：本轮已经报了两个或多个选项并要比较、挑选，必须 choose，options 列出原文选项，reply 留空。即使上轮在讨论餐厅或还没有完整菜单也一样，由系统核对后再推荐。choose=要帮忙选餐或点菜，switch=想更换上一道，coach=明确要求改善饮食。review=请求回顾，plan=请求计划。
meal 仅早餐/午餐/晚餐或空串。options 逐字摘取本轮菜名，保留原配料、价格、耗时，不能把店名当作店内的菜。用户未给菜单则为空。只有明确请你出主意时，ideas 可放两三个常见菜品作灵感，不带价格、耗时、功效，不宣称店内有售。
reason 仅明确自述，临时胃口 transient，聚餐 social，时间障碍 queue，其他 unknown。
选餐有明确依据时 preferred 逐字复制符合诉求的选项，cue 逐字复制决定性诉求。按需补充 priority、flavor。只有 chat、clarify、discuss 必须填写 reply。
不得假装执行操作、写入档案、给出诊断、承诺食品安全。Schema: """

SCHEMA = {
    "title": "DietLensTurn", "type": "object", "additionalProperties": False,
    "required": ["intent", "meal", "options", "reply", "reason"],
    "properties": {
        "intent": {"enum": ["clarify", "discuss", "switch", "chat", "decided", "record", "feedback", "choose", "coach", "review", "plan"]},
        "meal": {"enum": ["早餐", "午餐", "晚餐", ""]},
        "options": {"type": "array", "maxItems": 20, "items": {"type": "string", "maxLength": 100}},
        "topic": {"type":"string","maxLength":100},
        "ideas": {"type":"array","maxItems":4,"items":{"type":"string","maxLength":80}},
        "reply": {"type": "string", "maxLength": 150},
        "preferred": {"type": "string", "maxLength": 100},
        "cue": {"type": "string", "maxLength": 80},
        "reason": {"enum": ["queue", "social", "transient", "dislike", "salty", "unknown"]},
        "priority": {"enum": ["convenience", "taste", "undecided"]},
        "flavor": {"enum": ["light", "savory", "spicy", "sweet", "sour", ""]},
    },
}
MEALS = {"早餐": "早饭|早餐|早上", "午餐": "午饭|午餐|中午", "晚餐": "晚饭|晚餐|晚上|今晚"}
FLAVORS = {"light": "清淡|少油|不油|别太油", "spicy": "香辣|麻辣|想吃辣",
           "savory": "咸香", "sweet": "想吃甜|偏甜", "sour": "酸爽|想吃酸"}
FOCUS = {"add_on": "多吃.*菜|加.*青菜|补.*蔬菜", "timing": "慢点吃|吃慢|慢慢吃",
         "substitution": "少喝.*甜|少糖|控糖|少.*饮料"}


def match(mapping, text):
    return next((k for k, pattern in mapping.items() if re.search(pattern, text)), None)


def _ground(option, text):
    """Keep the quoted option intact when extraction dropped an ingredient or price."""
    if not option.strip() or option not in text:
        return None
    for part in re.split(r"[，,、/；;？?。！!]|还是|或是|或者|和", text):
        if option not in part:
            continue
        part = re.sub("|".join(MEALS.values()), "", part)
        part = re.sub(r"^(?:今天|明天)?(?:去|在).{1,40}?吃(?=.+)", "", part)
        part = re.sub(r"^(?:今天|明天|我|有|可选|吃|在|想在|可以选|选|[ ：:])+", "", part)
        part = re.split(r"怎么选|哪个好|选哪|帮我|里选|想多吃|预算", part)[0].strip()
        if option in part and len(part) <= 100:
            return part
    return option


def understand(harness, text, draft, history, pending):
    provider = harness.provider
    if isinstance(provider, StubModelProvider):
        raise ToolError("conversation_unavailable")
    try:
        if hasattr(provider, "for_task"):
            provider = provider.for_task("context")
        context = {k:v for k,v in draft.items() if k not in {"choice_id", "offer_id"} and v is not None}
        payload = {"对话": history[-6:], "草稿": context, "输入": text}
        if pending:
            payload["这顿已选"] = {k: pending[k] for k in ("name", "meal")}
        messages = [{"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]
        raw = provider.complete(messages, [], SCHEMA)
        data = json.loads(raw.content.strip().removeprefix("```json").removesuffix("```"))
        validate(data, SCHEMA)
        grounded = []
        for x in data["options"]:
            original = _ground(x, text) if data["intent"] in {"choose", "coach", "discuss"} else x if x in text else None
            if data["intent"] == "decided" and x in draft.get("options", []):
                original = x
            if original:
                grounded.append(original)
                if data.get("preferred") == x:
                    data["preferred"] = original
        data["options"] = grounded
        data["usage"] = {"model": raw.model, "input_tokens": raw.input_tokens,
                         "output_tokens": raw.output_tokens, "outcome": "validated"}
        return data
    except (ValueError, TypeError, ValidationError, ToolError, RuntimeError, OSError) as exc:
        raise ToolError("conversation_unavailable") from exc


def turn(harness, user_id, text, draft, *, command, history):
    text = text.strip()
    if not text:
        raise ToolError("empty_message")
    store = harness.store
    profile = store.get_profile(user_id)
    new_meal = match(MEALS, text)
    pending = harness.pending_meals(user_id)
    relevant = [p for p in pending if not new_meal or p["meal"] in ("", new_meal)]
    current = next((p for p in relevant if p["task_id"] == draft.get("choice_id")), None)
    if not current and len(relevant) == 1 and (not profile or profile.consents.get("history", True)):
        current = relevant[0]
    if new_meal and draft.get("meal") and new_meal != draft["meal"]:
        draft = {}
    if command:
        if not draft or text not in {"继续选这顿","早餐","午餐","晚餐","清淡点","香辣","都行","不限","预算20元","预算30元"}:
            raise ToolError("invalid_command")
        data = dict(intent="choose", meal="", options=[], reason="unknown", reply="")
        source = "local"
    else:
        data = understand(harness, text, draft, history, current)
        source = "model"
    intent = data["intent"]
    if intent == "discuss" and len(data["options"]) >= 2:
        intent = "choose"
    meal = new_meal or data["meal"] or draft.get("meal", "")
    if meal and draft.get("meal") and meal != draft["meal"]:
        draft = {}
    options = clean_options(data["options"] or draft.get("options", []))
    trace = []
    if intent == "switch" and draft.get("offered"):
        options = [o for o in options if o != draft["offered"]]
        trace.append("这次换一道，不改变以后的口味偏好")
    if not options and data.get("ideas") and intent in {"choose","coach","switch"}:
        options = clean_options([o for o in data["ideas"] if not re.search(r"\d|元|¥|￥", o)])
        trace.append("菜品仅供参考，实际供应和价格要看菜单")

    def result(kind, mode, reply, **extra):
        return dict(kind=kind, mode=mode, reply=reply, source=source, trace=trace, **extra)

    if intent in ("review", "plan"):
        return result(intent, "analyst" if intent == "review" else "assistant",
                      "去看看这段时间吃了什么吧。" if intent == "review" else "想从哪天开始安排？")
    if intent == "decided":
        name = "、".join(food_key(x) for x in clean_options(data["options"]))
        if not name and draft.get("offered") in draft.get("options", []):
            name = food_key(draft["offered"])
        if not name:
            return result("clarify", "companion", "最后选了什么？", draft=draft)
        item = harness.note_choice(user_id, name, meal, offer_id=draft.get("offer_id"))
        trace.append("保留这次选择，吃过后再由你确认实际吃了什么")
        return result("decided", "companion", "好呀，慢慢吃。", choice=item,
                      draft={"choice_id": item["task_id"], "meal": item["meal"]})
    if intent == "feedback" or (data["reason"] != "unknown" and re.search("上次|没吃|没买|没点|没按", text)):
        past = [a for a in store.list_actions(user_id) if a.decision == Decision.ADOPT
                and (not meal or a.context.meal == meal) and a.task_id
                and datetime.now(timezone.utc) - (a.decision_at or a.created_at) < timedelta(days=14)]
        named = re.search(r"(?:午餐|晚餐|早餐|中午|上次)(?:的)?([^，。？！、 ]{1,15}(?:面|饭|粥|粉|汤|饺子|沙拉))", text)
        if named:
            past = [a for a in past if named[1] in food_key(chosen(a))]
        if past:
            a = max(past, key=lambda row: row.decision_at or row.created_at)
            trace.append("仅供核对，尚未更新反馈")
            reason = classify_reason(text)
            return result("feedback", "companion", f"说的是那次{a.context.meal}的{chosen(a)}吗？",
                          task_id=a.task_id, note=text[:1000],
                          reason=data["reason"] if reason=="unknown" else reason)
        return result("listen", "companion", "知道了，这次临时换了安排。")
    if intent == "record":
        trace.append("没有自动写入用餐记录")
        if current and (meal and current["meal"] not in ("", meal) or "昨天" in text):
            current = None
        food = "、".join(data["options"]) or (current["name"] if current else "")
        return result("record", "companion", "这顿吃了什么？" if not food else "要把这顿记下来吗？",
                      meal=meal or (current["meal"] if current else ""), food=food,
                      choice=current, yesterday="昨天" in text)
    if intent in {"chat", "clarify", "discuss"}:
        trace.append("没有创建选餐任务")
        reply = data["reply"].strip()
        if not reply or re.search("已(经)?(保存|记|更新)|记下[来了啦]|记好[了啦]|保存[了啦]|不会过敏|绝对安全|确诊", reply):
            raise ToolError("conversation_unavailable")
        if intent in {"clarify", "discuss"}:
            topic = data.get("topic", "")
            state = {"topic": topic} if topic and topic in text else dict(draft)
            state["meal"] = meal
            if data["options"]:
                state["options"] = data["options"]
            return result("clarify" if intent == "clarify" else "listen", "companion", reply, draft=state)
        return result("listen", "companion", reply)

    amount = re.search(r"(?:预算|最多花|不超过)\s*[是为在￥¥]?\s*(\d+(?:\.\d+)?)|(\d+(?:\.\d+)?)\s*元以内", text)
    budget = None if text == "不限" else float(amount[1] or amount[2]) if amount else draft.get("budget")
    duration = re.search(r"(?:只有|只剩|还有|最多|仅剩|就剩)\s*(\d{1,3})\s*分钟", text)
    limit = int(duration[1]) if duration else draft.get("time_limit")
    priority = ("taste" if re.search("时间充裕|不赶|不急|慢慢等", text) else
                "convenience" if re.search("赶时间|快点|赶着|来不及", text) else
                data.get("priority") or draft.get("priority") or "undecided")
    flavor = match(FLAVORS, text) or data.get("flavor") or draft.get("flavor")
    focus = match(FOCUS, text) or draft.get("focus")
    coach = bool(focus or intent == "coach" or draft.get("coach"))
    if re.search("只选|不需要建议|别提醒|只想选", text):
        coach, focus = False, None
    state = dict(meal=meal, options=options, budget=budget, time_limit=limit, priority=priority,
                 flavor=flavor, focus=focus, coach=coach)
    if draft.get("topic"):
        state["topic"] = draft["topic"]
    if not options:
        return result("clarify", "assistant", "有菜单吗？也可以让我出几个主意。", draft=state, choices=["你来推荐"])
    if not meal:
        return result("clarify", "assistant", "打算哪顿吃？", draft=state, choices=["早餐", "午餐", "晚餐"])
    if not profile or "allergies" not in profile.confirmed_fields:
        return result("allergies", "assistant", "挑之前，有什么食物会让你过敏吗？", draft=state)
    if not draft.get("asked") and not flavor and profile.guidance_style == "ask_first" and len(options) > 1:
        return result("clarify", "assistant", "今天想吃什么口味？", draft={**state, "asked": True},
                      choices=["清淡点", "香辣", "都行"])
    if not draft.get("asked") and budget is None and re.search("便宜|省钱|预算|划算", text):
        return result("clarify", "assistant", "这顿想控制在多少钱以内？", draft={**state, "asked": True},
                      choices=["预算20元", "预算30元", "不限"])
    preferred = data.get("preferred")
    cue = data.get("cue")
    if preferred in options and cue and cue in text:
        options = [preferred] + [o for o in options if o != preferred]
        trace.append("本次选餐参考了你说的「" + cue + "」")
    task = harness.create_task(user_id)
    if data.get("usage"):
        harness._event(task, "model.result", data["usage"])
    task = harness.context(task.task_id, meal, options, priority, budget, flavor,
                           coaching=coach, time_limit=limit, focus=focus)
    trace.extend(task.context.reasons)
    trace.append(f"比较 {len(options)} 个选项，展示 {len(task.candidates)} 个")
    trace.append("这次想调整饮食" if coach else "只帮忙选餐，不追踪完成情况")
    if not task.candidates:
        return result("clarify", "assistant", "这些选项都不太合适，还有别的菜吗？",
                      draft={**state, "options": []}, task_id=task.task_id)
    mode = "coach" if coach else "assistant"
    harness._event(task, "policy.decision", {"mode": mode, "source": source, "trace": trace})
    first = food_key(task.candidates[0].option)
    reply = next(iter(task.context.reasons), f"我会选{first}。")
    return result("offer", mode, reply, task_id=task.task_id,
                  draft={**state, "offered": task.candidates[0].option, "offer_id": task.task_id, "asked": True})
