from datetime import datetime, timedelta, timezone
import json
import pytest
from dietlens_mvp import DietLensAgent, Harness, SQLiteStore
from dietlens_mvp.errors import ToolError
from dietlens_mvp.models import Execution, Decision
from dietlens_mvp.preferences import suggestions
from dietlens_mvp.model_provider import ModelResponse


class MenuModel:
    """Synthetic model responses for the diet policy tests. No network."""
    def complete(self, messages, tools, schema):
        text = json.loads(messages[-1]["content"])["输入"]
        dishes = ["花生面", "番茄面", "鸡肉饭", "面条", "牛肉面", "鸡肉饭28元30分钟", "番茄面24元9分钟",
                  "鸡肉饭28元", "面条30元"]
        options = [o for o in dishes if o in text and not any(o in d and o != d and d in text for d in dishes)]
        options.sort(key=text.index)
        intent = ("chat" if "累" in text or "谢谢" in text else "record" if "吃了" in text else
                  "feedback" if "没吃" in text else "switch" if "换一个" in text else "choose")
        return ModelResponse(json.dumps(dict(intent=intent, meal="", options=options, reply="辛苦啦。",
                                             reason="unknown", ideas=["面条","番茄鸡蛋饭"] if text=="你来推荐" else [])))


@pytest.fixture
def agent():
    a = DietLensAgent(Harness(SQLiteStore(":memory:"), MenuModel()))
    a.onboard("u", budget=None, allergies=["花生"], consents={"history": True, "reminders": True})
    return a


def test_groups_real_selection_not_first_option(agent):
    for index in [0, 1]:
        t = agent.begin("u", "午餐", ["鸡肉饭", "番茄面"])
        agent.adopt(t.task_id, index)
        agent.report(t.task_id, Execution.COMPLETE)
    assert not suggestions(agent.harness.store, "u")


@pytest.mark.parametrize("reason,first", [
    ("排队太久，赶着开会", "番茄面"), ("临时和同事聚餐", "鸡肉饭"),
    ("今天突然不想吃鸡肉", "鸡肉饭"), ("没说明", "鸡肉饭"),
])
def test_reason_and_correction(agent, reason, first):
    menu = ["鸡肉饭", "番茄面"]
    t = agent.begin("u", "午餐", menu)
    agent.adopt(t.task_id)
    agent.report(t.task_id, Execution.NOT_DONE, note=reason)
    assert first in agent.begin("u", "午餐", menu).candidates[0].behavior
    assert "鸡肉饭" in agent.begin("u", "晚餐", menu).candidates[0].behavior
    agent.correct_report(t.task_id, Execution.NOT_DONE, note="其实是临时聚餐")
    assert "鸡肉饭" in agent.begin("u", "午餐", menu).candidates[0].behavior


def test_turns_separate_choice_and_intake(agent):
    h = agent.harness
    assert h.turn("u", "今天加班好累啊")["mode"] == "companion"
    assert h.turn("u", "中午吃了碗牛肉面")["kind"] == "record"
    assert not h.store.list_meal_records("u")
    offer = h.turn("u", "午餐，鸡肉饭和番茄面怎么选？")
    assert offer["mode"] == "assistant"
    t = h._task(offer["task_id"])
    assert t.candidates[0].behavior == "选择鸡肉饭"
    h.decide(t.task_id, Decision.ADOPT, expected_version=t.version)
    assert h._task(t.task_id).state.value == 'done'
    assert not h.store.list_actions("u")
    assert not h.store.list_meal_records("u")


def test_only_relevant_followup_and_explicit_coach(agent):
    h = agent.harness
    first = h.turn("u", "中午吃什么？")
    assert first["kind"] == "clarify"
    second = h.turn("u", "有花生面、鸡肉饭和番茄面，想多吃蔬菜", first["draft"])
    assert second["mode"] == "coach"
    t = h._task(second["task_id"])
    assert t.context.meal == "午餐"
    assert all("花生" not in c.behavior for c in t.candidates)
    assert "蔬菜" in t.candidates[0].behavior
    assert not h.store.list_actions("u")


def test_allergies_and_deadlines(agent):
    h = agent.harness
    assert h.turn("new", "午餐鸡肉饭还是面条？")["kind"] == "allergies"
    result = h.turn("u", "午餐鸡肉饭28元30分钟、番茄面24元9分钟，只有15分钟，预算25元")
    assert [c.option for c in h._task(result["task_id"]).candidates] == ["番茄面24元9分钟"]


def test_llm_read_only_and_invalid_response_never_impersonates_the_model(agent):
    h = agent.harness
    class Model:
        def complete(self, messages, tools, response_schema):
            assert not tools
            return ModelResponse(json.dumps({"intent": "chat", "reply": "今天辛苦了。", "options": [], "meal": "", "reason": "unknown"}))
    h.provider = Model()
    result = h.turn("u", "忙完了")
    assert result["reply"] == "今天辛苦了。" and result["source"] == "model"
    h.provider.complete = lambda *args: ModelResponse('{"write":true}')
    with pytest.raises(ToolError, match="conversation_unavailable"):
        h.turn("u", "午餐鸡肉饭还是面条？")
    assert not h.store.list_actions("u")
    assert not [t for t in h.store.list_tasks("u") if t.task_type == "micro_action"]


def test_ambiguous_name_and_followup_are_understood_by_model(agent):
    h = agent.harness
    class Model:
        def complete(self, messages, tools, schema):
            payload = json.loads(messages[-1]["content"])
            if payload["输入"] == "牛new！":
                return ModelResponse(json.dumps(dict(intent="clarify", topic="牛new", meal="", options=[],
                    reply="牛new 是你想去吃的那家店吗？", reason="unknown")))
            assert payload["草稿"]["topic"] == "牛new"
            return ModelResponse(json.dumps(dict(intent="choose", meal="晚餐", options=["寿喜烧","烤肉"],
                reply="", reason="unknown")))
    h.provider = Model()
    reply = h.turn("u", "牛new！")
    assert reply["kind"] == "clarify" and reply["source"] == "model" and "牛new" in reply["reply"]
    assert not h.store.list_actions("u")
    follow = h.turn("u", "晚上去，寿喜烧、烤肉选哪个好？", reply["draft"])
    assert follow["kind"] == "offer" and follow["draft"]["options"] == ["寿喜烧","烤肉"]


def test_model_timeout_and_no_configuration_allow_only_explicit_commands(agent):
    from dietlens_mvp.model_provider import StubModelProvider
    class Offline:
        def complete(self, *args):
            raise ToolError("model_timeout")
    h = agent.harness
    for provider in [Offline(), StubModelProvider()]:
        h.provider = provider
        with pytest.raises(ToolError, match="conversation_unavailable"):
            h.turn("u", "牛new！")
        command = h.turn("u", "继续选这顿", {"meal":"午餐","options":["面条"]}, command=True)
        assert command["kind"] == "offer" and command["source"] == "local"


def test_model_cannot_emit_a_receipt_or_turn_store_name_into_a_dish(agent):
    class Model:
        def complete(self, messages, tools, schema):
            text = json.loads(messages[-1]["content"])["输入"]
            record = "吃了" in text
            return ModelResponse(json.dumps(dict(intent="record" if record else "choose",
                meal="晚餐", options=["寿喜烧"] if record else ["寿喜烧", "烤肉"], reason="unknown",
                reply="记下了，晚餐吃了寿喜烧。" if record else "")))
    h = agent.harness
    h.provider = Model()
    record = h.turn("u", "晚餐吃了寿喜烧")
    assert "记下了" not in record["reply"] and not h.store.list_meal_records("u")
    offer = h.turn("u", "晚上去牛new吃寿喜烧还是烤肉？")
    assert offer["draft"]["options"] == ["寿喜烧", "烤肉"]


def test_restaurant_advice_can_stay_in_conversation_without_suggesting_a_menu(agent):
    h = agent.harness
    class Model:
        def complete(self, messages, tools, schema):
            payload = json.loads(messages[0]["content"])
            assert payload["对话"][0]["text"] == "小满餐厅"
            return ModelResponse(json.dumps(dict(intent="discuss", meal="晚餐", topic="小满餐厅",
                options=[], ideas=["套餐A"], reason="unknown", reply="两个人可以先点小份，不够再加。")))
    h.provider = Model()
    reply = h.turn("unprofiled", "晚上两个人第一次去，怎么点？", {"topic":"小满餐厅"},
                   history=[{"role":"user", "text":"小满餐厅"}])
    assert reply["kind"] == "listen" and "小份" in reply["reply"]
    assert reply["draft"]["meal"] == "晚餐" and reply["draft"]["topic"] == "小满餐厅"
    assert not h.store.list_tasks("unprofiled")


def test_feedback_opportunity_expires_without_penalty(agent):
    h = agent.harness
    t = agent.begin("u", "午餐", ["鸡肉饭"])
    agent.adopt(t.task_id)
    now = datetime.now(timezone.utc)
    assert h.opportunity("u", now)["kind"] == "defer"
    later = now + timedelta(hours=3)
    due = h.opportunity("u", later)
    assert due["kind"] == "feedback" and due["task_id"] == t.task_id
    h.acknowledge("u", due["id"], "dismiss", later)
    assert h.opportunity("u", later)["kind"] == "silent"
    assert h.opportunity("u", now + timedelta(days=2))["kind"] == "silent"
    assert h.store.list_actions("u")[0].execution is None
    assert h.turn("u", "晚饭番茄面还是鸡肉饭？")["kind"] == "offer"

def test_resume_preserves_original_menu_and_personal_budget(agent):
    h = agent.harness
    d = {"meal":"午餐", "options":["鸡肉饭28元", "番茄面22元"], "coach":True, "focus":"add_on"}
    first = h.turn("u", "继续选这顿", d)
    assert first["draft"]["options"] == d["options"]
    second = h.turn("u", "预算25元", first["draft"])
    assert [c.option for c in h._task(second["task_id"]).candidates] == ["番茄面22元"]
    dinner = h.turn("u", "晚餐鸡肉饭28元和面条30元选什么？", second["draft"])
    assert dinner["draft"]["budget"] is None and dinner["mode"] == "assistant"


def test_no_menu_uses_opt_in_ideas_without_making_up_prices(agent):
    h = agent.harness
    first = h.turn("u", "中午吃什么？")
    second = h.turn("u", "你来推荐", first["draft"])
    assert second["kind"] == "offer"
    assert all("元" not in c.option for c in h._task(second["task_id"]).candidates)


def test_model_does_not_override_price_or_remove_allergen(agent):
    class Model:
        def complete(self,*args):
            return ModelResponse(json.dumps(dict(intent="choose", meal="午餐", options=["鸡肉饭","面条"],reason="unknown",reply="")))
    h = agent.harness
    h.provider = Model()
    result = h.turn("u", "午餐花生鸡肉饭30元、面条18元，预算20元")
    assert [c.option for c in h._task(result["task_id"]).candidates] == ["面条18元"]


def test_time_barrier_does_not_apply_to_unhurried_choice(agent):
    h = agent.harness
    t = agent.begin("u", "午餐", ["鸡肉饭"])
    agent.adopt(t.task_id)
    agent.report(t.task_id, Execution.NOT_DONE, note="昨天排队太久")
    for text, expected in [("午餐鸡肉饭还是番茄面？今天时间充裕", "鸡肉饭"),
                           ("午餐鸡肉饭还是番茄面？赶时间", "番茄面")]:
        result = h.turn("u", text)
        assert h._task(result["task_id"]).candidates[0].option == expected


def test_long_term_rule_revokes_and_cannot_migrate(agent):
    h = agent.harness
    for n in range(3):
        t = agent.begin("u","午餐",["烤鸡饭"])
        agent.adopt(t.task_id)
        agent.report(t.task_id, Execution.NOT_DONE, note="不喜欢这道菜")
        action = h.store.get_action(h._task(t.task_id).selected_action_id)
        action.decision_at -= timedelta(days=n)
        h.store.save_action(action, f"shift:{n}")
    proposal = h.opportunity("u")
    assert proposal["kind"] == "preference"
    agent.correct_report(t.task_id, Execution.NOT_DONE, note="其实是临时聚餐")
    with pytest.raises(ToolError, match="version_conflict"):
        h.acknowledge("u", proposal["id"], "open")
    assert not h.store.get_profile("u").dislikes


def test_repeated_quick_choices_offer_optional_simplification(agent):
    h = agent.harness
    for n in range(3):
        t = h.turn("u", "午餐鸡肉饭还是番茄面？")
        task = h._task(t["task_id"])
        h.decide(task.task_id, Decision.ADOPT, 0)
        row = h._task(task.task_id)
        row.linked_objects["choice_at"] = (datetime.now(timezone.utc)-timedelta(days=n)).isoformat()
        h.store.save_task(row)
    item = h.opportunity("u")
    assert item["kind"] == "compact"
    assert h.store.get_profile("u").guidance_style is None
    h.acknowledge("u", item["id"], "open")
    assert h.store.get_profile("u").guidance_style == "one_recommendation"

def test_model_can_relate_current_request_but_not_send_history_or_override_budget(agent):
    h = agent.harness
    class Model:
        def complete(self,messages,tools,schema):
            assert not tools and "花生" not in str(messages)
            return ModelResponse(json.dumps(dict(intent="choose", meal="午餐",
                options=["鸡肉饭28元","番茄面32元"],reason="unknown",reply="",
                preferred="番茄面32元", cue="想吃带汤的")))
    h.provider=Model()
    message="午餐鸡肉饭28元和番茄面32元，想吃带汤的"
    offer=h.turn("u",message)
    assert h._task(offer["task_id"]).candidates[0].option == "番茄面32元"
    strict=h.turn("u",message+"，预算30元")
    assert [a.option for a in h._task(strict["task_id"]).candidates] == ["鸡肉饭28元"]


def test_old_feedback_does_not_attach_to_different_dish(agent):
    t = agent.begin("u","午餐",["鱼汤"])
    agent.adopt(t.task_id)
    r = agent.harness.turn("u","昨天午餐的鸡肉饭没吃")
    assert r.get("task_id") != t.task_id


def test_only_explicit_reason_is_persisted_on_confirmation(agent):
    t = agent.begin("u","晚餐",["番茄面"])
    agent.adopt(t.task_id)
    h = agent.harness
    h.feedback(t.task_id, Execution.NOT_DONE, note="同事约我出去啦", reason="social")
    assert h.store.list_actions("u")[0].feedback_history[-1]["reason"] == "social"
    agent.correct_report(t.task_id, Execution.NOT_DONE, note="其实是排队")
    assert h.store.list_actions("u")[0].feedback_history[-1]["reason"] == "queue"


def test_two_ignored_prompts_defer_but_new_requests_remain_available(agent):
    h=agent.harness
    from dietlens_mvp.models import InventoryItem
    at=datetime(2026,12,1,4,tzinfo=timezone.utc)
    for n in range(3):
        now=at+timedelta(days=n,minutes=-n)
        h.store.save_inventory_item(InventoryItem(str(n),"u",str(n),"菜心",3,"个",expires_on=str(now.date())))
        item=h.opportunity("u",now)
        if n<2:
            assert item["kind"]=="inventory"
            h.acknowledge("u",item["id"],"dismiss",now)
    assert item["kind"]=="silent" and item.get("resume")
    assert h.turn("u","午餐鸡肉饭还是番茄面？")["kind"]=="offer"


def test_passive_impression_is_not_replayed_and_reduces_interruptions(agent):
    from dietlens_mvp.models import InventoryItem
    h = agent.harness
    at = datetime(2026, 12, 1, 4, tzinfo=timezone.utc)
    for n in range(3):
        now = at + timedelta(days=n)
        h.store.save_inventory_item(InventoryItem(str(n), "u", str(n), "菜心", 1, "份",
                                                 expires_on=str(now.date() + timedelta(days=1))))
        item = h.opportunity("u", now)
        if n < 2:
            assert item["kind"] == "inventory" and item["text"].endswith(f"{now.date()+timedelta(days=1)}。")
            h.acknowledge("u", item["id"], "shown", now)
            assert h.opportunity("u", now + timedelta(minutes=1))["id"] == item["id"]
    assert item["kind"] == "silent" and datetime.fromisoformat(item["resume"]) > now


def test_followup_switch_and_stop_do_not_invent_menu_items(agent):
    h = agent.harness
    suggested = h.turn("u", "中午推荐一下？")
    assert suggested["kind"] == "clarify" and not suggested["draft"]["options"]
    offer = h.turn("u", "午餐鸡肉饭和番茄面怎么选？")
    other = h.turn("u", "换一个吧", offer["draft"])
    assert h._task(other["task_id"]).candidates[0].option == "番茄面"
    assert not h.turn("u", "谢谢啦！", other["draft"]).get("task_id")


def test_spoken_choice_survives_reopening_and_finishes_with_actual_dish(agent):
    h = agent.harness
    class Model:
        def complete(self, messages, tools, schema):
            payload = json.loads(messages[0]["content"])
            going = payload["输入"] == "我去吃鸡蛋面了"
            if not going:
                assert payload["这顿已选"] == {"name":"鸡蛋面","meal":"午餐"}
            return ModelResponse(json.dumps(dict(intent="decided" if going else "record", meal="",
                options=["鸡蛋面"] if going else [], reason="unknown", reply="")))
    h.provider = Model()
    turn = h.turn("u", "我去吃鸡蛋面了", {"meal":"午餐","options":["蛋炒饭","鸡蛋面"]})
    assert turn["kind"] == "decided"
    assert not h.store.list_meal_records("u") and not h.store.list_actions("u")
    other = Harness(h.store, h.provider)
    pending = other.pending_meals("u")[0]
    assert pending["name"] == "鸡蛋面" and pending["meal"] == "午餐"
    assert other.pending_meals("someone-else") == []
    follow = other.turn("u", "吃完了")
    assert follow["kind"] == "record" and follow["food"] == "鸡蛋面"
    assert follow["choice"]["task_id"] == pending["task_id"]
    assert not other.store.list_meal_records("u")
    args = dict(expected_version=pending["version"], name="牛肉面", meal="午餐", meal_date=pending["date"])
    for _ in range(2):
        other.resolve_meal(pending["task_id"], "record", **args)
    assert [r.name for r in other.store.list_meal_records("u")] == ["牛肉面"]
    assert not other.pending_meals("u")
    assert not other.store.list_actions("u")


def test_chosen_alternative_can_be_left_unlogged(agent):
    h = agent.harness
    t = h.turn("u","午餐鸡肉饭还是番茄面？")
    picked = h.decide(t["task_id"], Decision.ADOPT, 1)
    item = h.pending_meals("u")[0]
    assert item["name"] == "番茄面"
    assert not h.pending_meals("u", datetime.now(timezone.utc) + timedelta(hours=25))
    with pytest.raises(ToolError, match="version_conflict"):
        h.resolve_meal(picked.task_id,"dismiss",expected_version=picked.version-1)
    h.resolve_meal(picked.task_id,"dismiss",expected_version=picked.version)
    assert not h.pending_meals("u")
    assert not h.store.list_meal_records("u") and not h.store.list_actions("u")


def test_other_meal_does_not_take_over_an_unfinished_choice(agent):
    h = agent.harness
    task = h.turn("u","午餐鸡肉饭还是番茄面？")
    h.decide(task["task_id"], Decision.ADOPT)
    record = h.turn("u", "晚上吃了面条")
    assert record["food"] == "面条" and not record.get("choice")
    assert h.pending_meals("u")[0]["name"] == "鸡肉饭"
