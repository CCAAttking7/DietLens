"""Exercise API ownership checks without network or a hosted account."""
import importlib
from datetime import date
from types import SimpleNamespace

import pytest

pytest.importorskip('fastapi')
from fastapi import HTTPException
from pydantic import ValidationError
from starlette.requests import Request
from dietlens_mvp import DietLensAgent, Harness, InMemoryStore
from dietlens_mvp.models import Task, Profile
from dietlens_mvp.meal_records import MealRecordService
from dietlens_mvp.planning import PlanningService
from dietlens_mvp.models import PlanItem
from dietlens_mvp.models import InventoryItem


@pytest.fixture
def api_module(monkeypatch, tmp_path):
    monkeypatch.setenv('DIETLENS_ENV_FILE', str(tmp_path / 'missing.env'))
    monkeypatch.setenv('DIETLENS_STORAGE', 'sqlite')
    monkeypatch.setenv('DIETLENS_DB', str(tmp_path / 'api.db'))
    monkeypatch.setenv('DIETLENS_AUTH_MODE', 'demo')
    monkeypatch.setenv('DIETLENS_API_KEY', '')
    module = importlib.import_module('api_server')
    store = InMemoryStore()
    monkeypatch.setattr(module, 'store', store)
    monkeypatch.setattr(module, 'agent', DietLensAgent(Harness(store)))
    monkeypatch.setattr(module, 'meal_records', MealRecordService(store))
    monkeypatch.setattr(module, 'planning', PlanningService(store))
    monkeypatch.setattr(module, 'authenticator', SimpleNamespace(user_id=lambda token: 'owner'))
    return module


def request(token=True):
    return Request({'type': 'http', 'headers': [(b'authorization', b'Bearer synthetic-token')] if token else []})


def test_feedback_api_persists_performed_date(api_module):
    api_module.agent.onboard("owner", budget=20, allergies=[], consents={"review_history": True})
    task = api_module.agent.begin("owner", "lunch", ["chicken rice", "tomato noodles"])
    api_module.agent.adopt(task.task_id)

    body = api_module.FeedbackBody(execution="complete", performed_at=date(2026, 12, 9))
    api_module.feedback(task.task_id, body, request())

    action = api_module.store.list_actions("owner")[0]
    assert action.feedback_history[-1]["performed_at"] == "2026-12-09"


def test_task_response_includes_authoritative_selected_action_feedback(api_module):
    api_module.agent.onboard("owner", budget=20, allergies=[], consents={"review_history": True})
    task = api_module.agent.begin("owner", "lunch", ["chicken rice", "tomato noodles"])
    api_module.agent.adopt(task.task_id)
    api_module.agent.report(task.task_id, api_module.Execution.PARTIAL, note="Saved note", performed_at="2026-12-12")

    result = api_module.task_json(api_module.agent.harness._task(task.task_id))
    selected = next(candidate for candidate in result["candidates"] if candidate["action_id"] == result["selected_action_id"])

    assert selected["feedback_history"][-1]["execution"] == "partial"
    assert selected["feedback_history"][-1]["performed_at"] == "2026-12-12"
    assert selected["feedback_history"][-1]["note"] == "Saved note"


def test_message_api_marks_model_fallback_for_recovery_ui(api_module):
    class FailingProvider:
        def complete(self, messages, tools, response_schema):
            raise RuntimeError("provider unavailable")

    api_module.store.put_profile(Profile("owner", allergies=[], confirmed_fields=["allergies"]))
    api_module.agent = DietLensAgent(Harness(api_module.store, FailingProvider()))
    task = api_module.agent.harness.create_task("owner")

    result = api_module.message(task.task_id, api_module.Message(content="晚餐有鸡蛋和番茄"), request())

    assert result["model_status"] == "manual_fallback"
    assert result["task"]["state"] == "created"


def test_recent_tasks_requires_login_and_matching_owner(api_module):
    with pytest.raises(HTTPException) as missing:
        api_module.recent_tasks(request(False), 'owner')
    assert missing.value.status_code == 401
    with pytest.raises(HTTPException) as other:
        api_module.recent_tasks(request(), 'someone-else')
    assert other.value.status_code == 403


def test_generic_task_request_only_accepts_micro_action(api_module):
    assert api_module.TaskCreate(user_id='owner').task_type == 'micro_action'
    with pytest.raises(ValidationError):
        api_module.TaskCreate(user_id='owner', task_type='explore')


def test_food_browsing_works_without_a_profile_and_is_not_personalized(api_module, monkeypatch):
    from dietlens_mvp.sources import FoodSourceRegistry, LocalFoodCatalogSource
    registry = FoodSourceRegistry(
        off=SimpleNamespace(search=lambda query, limit: []),
        china=None,
        local=LocalFoodCatalogSource(),
    )
    monkeypatch.setattr(api_module, 'food_registry', registry)

    result = api_module.foods_search('owner', request(), '燕麦')

    assert result['personalized'] is False
    assert result['assessments'][0]['record']['source_id'] == '173904'


def test_local_food_registry_does_not_call_network_sources():
    from dietlens_mvp.sources import FoodSourceRegistry, LocalFoodCatalogSource
    registry = FoodSourceRegistry(local=LocalFoodCatalogSource(), online=False)

    records, failures = registry.search('燕麦')

    assert records[0].source_id == '173904'
    assert failures == {}


def test_recent_tasks_only_returns_own_meal_tasks(api_module):
    own = Task(user_id='owner')
    api_module.store.save_task(own)
    api_module.store.save_task(Task(user_id='someone-else'))
    api_module.store.save_task(Task(user_id='owner', task_type='profile_update'))
    assert [item['task_id'] for item in api_module.recent_tasks(request(), 'owner')] == [own.task_id]


def test_resume_task_cannot_read_another_account(api_module):
    other = Task(user_id='someone-else')
    api_module.store.save_task(other)
    with pytest.raises(HTTPException) as caught:
        api_module.authenticated_task(request(), other.task_id)
    assert caught.value.status_code == 403


def test_meal_record_list_requires_login_and_matching_owner(api_module):
    with pytest.raises(HTTPException) as missing:
        api_module.meal_record_list('owner', request(False))
    assert missing.value.status_code == 401
    with pytest.raises(HTTPException) as other:
        api_module.meal_record_list('someone-else', request())
    assert other.value.status_code == 403


def test_meal_record_list_is_recent_owned_active_and_bounded(api_module):
    service = api_module.meal_records
    def save(user, day, name):
        return service.confirm(service.preview(user, meal_date=day, meal_slot='lunch', name=name))
    save('owner', '2026-11-03', 'earlier')
    latest = save('owner', '2026-11-04', 'latest')
    deleted = save('owner', '2026-11-05', 'deleted')
    service.delete(deleted.record_id, expected_version=deleted.version)
    save('someone-else', '2026-11-06', 'private')
    records = api_module.meal_record_list('owner', request(), limit=1)
    assert len(records) == 1
    assert records[0]['record_id'] == latest.record_id
    assert records[0]['version'] == latest.version
    assert len(api_module.meal_record_list('owner', request())) == 2
    with pytest.raises(HTTPException) as invalid:
        api_module.meal_record_list('owner', request(), limit=101)
    assert invalid.value.status_code == 422


def test_quick_log_is_a_resumable_harness_task(api_module):
    api_module.store.put_profile(Profile('owner'))
    body = api_module.MealRecordBody(user_id='owner', meal_date='2026-11-05', meal_slot='lunch', name='番茄面')
    preview = api_module.quick_log_preview(body, request())
    assert preview['task']['task_type'] == 'quick_log'
    assert preview['task']['state'] == 'created'
    assert preview['task']['pending_record']['record_id'] == preview['record']['record_id']
    confirm = api_module.QuickLogConfirmBody(task_id=preview['task']['task_id'], record_id=preview['record']['record_id'], user_id='owner', meal_date='2026-11-05', meal_slot='lunch', name='番茄面')
    result = api_module.quick_log_confirm(confirm, request(), operation_key='quick-log-test')
    assert result['task']['state'] == 'done'
    assert result['task']['linked_objects']['meal_record_id'] == result['record']['record_id']
    assert len(api_module.meal_records.list('owner')) == 1


def test_quick_log_rejects_confirmation_that_changes_the_preview(api_module):
    api_module.store.put_profile(Profile('owner'))
    preview = api_module.quick_log_preview(api_module.MealRecordBody(user_id='owner', meal_date='2026-11-05', meal_slot='lunch', name='番茄面'), request())
    changed = api_module.QuickLogConfirmBody(task_id=preview['task']['task_id'], record_id=preview['record']['record_id'], user_id='owner', meal_date='2026-11-05', meal_slot='lunch', name='临时改成炒饭')
    with pytest.raises(Exception) as caught:
        api_module.quick_log_confirm(changed, request(), operation_key='quick-log-changed')
    assert getattr(caught.value, 'detail', {}).get('code') == 'quick_log_draft_changed'
    assert api_module.meal_records.list('owner') == []


def test_plan_preview_and_confirm_are_linked_to_a_resumable_task(api_module):
    api_module.store.put_profile(Profile('owner'))
    body = api_module.PlanBody(user_id='owner', start_date='2026-11-05', days=1, servings=1, items=[api_module.PlanItemBody(item_id='lunch', meal_date='2026-11-05', meal_slot='lunch', name='番茄面', ingredient_id='番茄', quantity=1, unit='份')])
    preview = api_module.plan_preview(body, request())
    assert preview['task_id']
    assert api_module.agent.harness._task(preview['task_id']).task_type == 'plan'
    saved = api_module.plan_confirm(preview['plan_id'], request())
    assert saved['status'] == 'confirmed'
    assert api_module.agent.harness._task(preview['task_id']).state.value == 'done'


def test_plan_reads_require_login_and_matching_owner(api_module):
    with pytest.raises(HTTPException) as missing:
        api_module.plan_list('owner', request(False))
    assert missing.value.status_code == 401
    with pytest.raises(HTTPException) as other:
        api_module.plan_list('someone-else', request())
    assert other.value.status_code == 403
    plan=api_module.planning.preview('someone-else',start_date='2026-11-04',days=1,servings=1,
                                   items=[PlanItem('l','2026-11-04','lunch','private','rice',1,'份')])
    with pytest.raises(HTTPException) as read:
        api_module.plan_read(plan.plan_id, request())
    assert read.value.status_code == 403


def test_saved_plans_exclude_drafts_and_other_users_but_keep_old_versions(api_module):
    def create(user,day):
        return api_module.planning.preview(user,start_date=day,days=1,servings=1,
                                          items=[PlanItem('l',day,'lunch','meal','rice',1,'份')])
    first=create('owner','2026-11-04');api_module.planning.confirm(first.plan_id)
    second=create('owner','2026-11-04');api_module.planning.confirm(second.plan_id, slot_decisions={'l': 'replace'})
    create('owner','2026-11-05')
    private=create('someone-else','2026-11-06');api_module.planning.confirm(private.plan_id)
    plans=api_module.plan_list('owner',request())
    assert {plan['plan_id'] for plan in plans}=={first.plan_id,second.plan_id}
    assert {plan['status'] for plan in plans}=={'confirmed'}
    active = [slot for slot in api_module.store.list_active_meal_slots('owner') if slot.effective_to is None]
    assert len(active) == 1 and active[0].plan_id == second.plan_id
    assert len(api_module.plan_list('owner',request(),limit=1))==1
    with pytest.raises(HTTPException) as invalid:
        api_module.plan_list('owner',request(),limit=101)
    assert invalid.value.status_code==422


def test_inventory_boundary_preserves_version_and_rejects_foreign_id(api_module):
    api_module.planning.inventory_upsert(InventoryItem('foreign','someone-else','rice','private',100,'g'))
    with pytest.raises(HTTPException) as other:
        api_module.inventory(api_module.InventoryBody(inventory_id='foreign',user_id='owner',ingredient_id='rice',name='meal',quantity=1,unit='g'),request())
    assert other.value.status_code==403
    saved=api_module.inventory(api_module.InventoryBody(inventory_id='own',user_id='owner',ingredient_id='rice',name='meal',quantity=100,unit='g'),request())
    for quantity in [90,80]:
        saved=api_module.inventory(api_module.InventoryBody(inventory_id='own',user_id='owner',ingredient_id='rice',name='meal',quantity=quantity,unit='g',version=saved['version']),request())
    assert saved['version']==3 and saved['quantity']==80


@pytest.mark.parametrize('query',['', '  ', 'x'*121])
def test_food_query_rejected_before_external_request(api_module,query,monkeypatch):
    def forbidden(*args,**kwargs):
        raise AssertionError('invalid query must not contact sources')
    monkeypatch.setattr(api_module,'search_result',forbidden)
    with pytest.raises(HTTPException) as invalid:
        api_module.foods_search('owner',request(),query)
    assert invalid.value.status_code==400

def test_companion_revisions_keep_choice_and_require_fresh_version(api_module):
    api_module.agent.onboard("owner", budget=None, allergies=[])
    reply = api_module.companion_turn(api_module.TurnBody(user_id="owner", content="继续选这顿",
        command=True, draft=api_module.TurnDraft(meal="午餐",options=["鸡肉饭","番茄面"])), request())
    task=reply["task"]
    revised=api_module.confirm_context(task["task_id"], api_module.ContextConfirm(
        meal="午餐", options=["番茄面", "鸡肉饭"]), request())
    assert revised["context"]["coaching"] is False
    with pytest.raises(HTTPException) as e:
        api_module.confirm(task["task_id"],api_module.DecisionBody(expected_version=task["version"]),request())
    assert e.value.status_code==409
    assert not api_module.store.list_actions("owner")


def test_companion_cross_user_blocked(api_module):
    with pytest.raises(HTTPException) as e:
        api_module.companion_turn(api_module.TurnBody(user_id="someone-else", content="午餐吃什么？"), request())
    assert e.value.status_code == 403
    with pytest.raises(HTTPException) as e:
        api_module.companion_opportunity('someone-else', request())
    assert e.value.status_code == 403


def test_unconfigured_companion_does_not_respond_or_open_a_task(api_module):
    with pytest.raises(HTTPException) as exc:
        api_module.companion_turn(api_module.TurnBody(user_id="owner", content="牛new！"), request())
    assert exc.value.status_code == 503 and exc.value.detail["code"] == "conversation_unavailable"
    assert not api_module.store.list_tasks("owner")


def test_meal_choice_requires_owner_and_confirmation(api_module):
    item = api_module.agent.harness.note_choice("another", "鸡蛋面", "午餐")
    assert not api_module.pending_meals("owner", request())
    body = api_module.MealOutcome(outcome="record", name="鸡蛋面", meal_date=item["date"],
                                meal="午餐", expected_version=item["version"])
    with pytest.raises(HTTPException) as e:
        api_module.resolve_meal(item["task_id"], body, request())
    assert e.value.status_code == 403
    assert not api_module.store.list_meal_records("another")


def test_explicit_coaching_toggle_on_same_meal_revision_is_honored(api_module):
    api_module.agent.onboard("owner", budget=None, allergies=[])
    created = api_module.create_task(api_module.TaskCreate(user_id="owner"), request())
    first = api_module.confirm_context(created["task_id"], api_module.ContextConfirm(
        meal="午餐", options=["鸡肉饭", "番茄面"], coaching=False, expected_version=created["version"]), request())
    assert first["context"]["coaching"] is False
    toggled = api_module.confirm_context(created["task_id"], api_module.ContextConfirm(
        meal="午餐", options=["鸡肉饭", "番茄面"], coaching=True, expected_version=first["version"]), request())
    assert toggled["context"]["coaching"] is True


def test_quick_log_confirm_auto_closes_matching_pending_meal_choice(api_module):
    item = api_module.agent.harness.note_choice("owner", "鸡肉饭", "午餐")
    assert len(api_module.pending_meals("owner", request())) == 1

    # Logging dinner on the same day must NOT close the pending lunch choice
    dinner_prev = api_module.quick_log_preview(api_module.MealRecordBody(
        user_id="owner", meal_date=item["date"], meal_slot="dinner", name="番茄面"), request())
    api_module.quick_log_confirm(api_module.QuickLogConfirmBody(
        task_id=dinner_prev["task"]["task_id"], record_id=dinner_prev["record"]["record_id"],
        user_id="owner", meal_date=item["date"], meal_slot="dinner", name="番茄面"), request())
    assert len(api_module.pending_meals("owner", request())) == 1

    # Logging lunch (even using English "lunch") closes the pending Chinese "午餐" choice
    lunch_prev = api_module.quick_log_preview(api_module.MealRecordBody(
        user_id="owner", meal_date=item["date"], meal_slot="lunch", name="鸡肉饭"), request())
    api_module.quick_log_confirm(api_module.QuickLogConfirmBody(
        task_id=lunch_prev["task"]["task_id"], record_id=lunch_prev["record"]["record_id"],
        user_id="owner", meal_date=item["date"], meal_slot="lunch", name="鸡肉饭"), request())
    assert api_module.pending_meals("owner", request()) == []
