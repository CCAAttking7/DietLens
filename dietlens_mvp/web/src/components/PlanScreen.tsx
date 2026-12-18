import { useEffect, useRef, useState } from 'react'
import { api, type Plan } from '../lib/api'
import { useSessionDraft } from '../lib/useSessionDraft'
import { SavedPlans } from './SavedPlans'
import { ShoppingPanel } from './ShoppingPanel'

const slots = [{ key: 'breakfast', label: '早餐' }, { key: 'lunch', label: '午餐' }, { key: 'dinner', label: '晚餐' }]
const localDate = () => {
  const date = new Date()
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`
}

export function PlanScreen({ userId }: { userId: string }) {
  const [startDate, setStartDate] = useSessionDraft(`${userId}:plan-date`, localDate())
  const [meals, setMeals] = useSessionDraft(`${userId}:plan-meals`, slots.map(slot => ({ ...slot, name: '', ingredient: '', quantity: '', unit: '份' })))
  const [draft, setDraft] = useSessionDraft<Plan | null>(`${userId}:plan-preview`, null)
  const [view, setView] = useState<'editor'|'saved'>('editor')
  const [copyCandidate, setCopyCandidate] = useState<Plan|null>(null)
  const copyPromptRef = useRef<HTMLElement>(null)
  useEffect(() => { if (copyCandidate) { copyPromptRef.current?.scrollIntoView({block:'nearest'}); copyPromptRef.current?.focus() } }, [copyCandidate])
  const [expanded, setExpanded] = useState(() => meals.filter(meal => meal.name || meal.key === 'lunch').map(meal => meal.key))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [checkingDraft, setCheckingDraft] = useState(Boolean(draft))
  const [draftError, setDraftError] = useState('')
  const [draftAttempt, setDraftAttempt] = useState(0)
  const [conflicts, setConflicts] = useState<Array<{item_id:string;meal_date:string;meal_slot:string;current_name:string}>>([])
  const [slotDecisions, setSlotDecisions] = useState<Record<string,'replace'|'keep'>>({})
  const [activeSlots, setActiveSlots] = useState<Array<Record<string,any>>>([])
  const currentSlots = activeSlots.filter(slot => slot.effective_to == null)
  const [alternative, setAlternative] = useState(false)
  useEffect(() => {
    if (!draft) return
    let active = true
    setCheckingDraft(true); setDraftError('')
    api.plan(draft.plan_id).then(async plan => {
      if (!active) return
      setDraft(plan)
      if (plan.status === 'confirmed') setActiveSlots(await api.planActiveSlots(plan.plan_id))
    })
      .catch(e => { if (active) setDraftError(e instanceof Error ? e.message : '无法恢复计划，请重试') })
      .finally(() => { if (active) setCheckingDraft(false) })
    return () => { active = false }
    // Revalidate the cached draft on entry; commands return subsequent fresh state.
  }, [userId, draftAttempt])

  function invalidate() {
    if (draft) setNotice(draft.status === 'confirmed' ? '原计划已保存。修改后需重新预览；替换单餐时会保留版本来源。' : '内容已修改，请重新预览后确认。')
    setDraft(null); setError(''); setConflicts([]); setSlotDecisions({})
  }
  function update(index: number, field: string, value: string) {
    invalidate()
    setMeals(current => current.map((meal, i) => i === index ? { ...meal, [field]: value } : meal))
  }
  async function run(action: () => Promise<void>) {
    if (busy || checkingDraft || draftError) return
    setBusy(true); setError('')
    try { await action() } catch (e) { setError(e instanceof Error ? e.message : '计划暂时无法保存') } finally { setBusy(false) }
  }
  const preview = () => run(async () => {
    const selected = meals.filter(meal => meal.name.trim())
    if (!startDate) throw new Error('请先选择计划日期')
    if (!selected.length) throw new Error('先填写一餐即可，其他餐次可以留空')
    if (selected.some(meal => !meal.quantity.trim() || !Number.isFinite(Number(meal.quantity)) || Number(meal.quantity) <= 0)) throw new Error('请填写大于 0 的有效数量')
    const items = selected.map(meal => ({ item_id: `web-${startDate}-${meal.key}`, meal_date: startDate, meal_slot: meal.key, name: meal.name.trim(), ingredient_id: meal.ingredient.trim() || meal.name.trim(), ingredient_name: meal.ingredient.trim() || meal.name.trim(), quantity: Number(meal.quantity), unit: meal.unit, servings: 1 }))
    const next = await api.planPreview({ user_id: userId, start_date: startDate, days: 1, servings: 1, items, alternative })
    setDraft(next); setNotice(''); setConflicts([]); setSlotDecisions({})
  })
  const confirm = () => run(async () => {
    if (!draft) return
    if (draft.alternative) {
      setDraft(await api.planConfirm(draft.plan_id))
      setNotice('备选计划已保存，当前安排保持不变。')
      return
    }
    if (!conflicts.length) {
      const found = await api.planConflicts(draft.plan_id)
      if (found.length) { setConflicts(found); setSlotDecisions({}); return }
    }
    if (conflicts.some(conflict => !slotDecisions[conflict.item_id])) throw new Error('请先为每个冲突餐次作出选择。')
    const decisions = Object.fromEntries(conflicts.map(conflict => [conflict.item_id, slotDecisions[conflict.item_id]]))
    const saved = await api.planConfirm(draft.plan_id, decisions)
    setDraft(saved); setActiveSlots(await api.planActiveSlots(saved.plan_id)); setConflicts([])
    setNotice('计划已保存。')
  })
  const cancel = () => run(async () => { if (draft) { await api.planCancel(draft.plan_id); setDraft(null); setNotice('预览已取消，填写的内容仍然保留。') } })
  function copy(plan: Plan) {
    setStartDate(plan.start_date)
    const next = slots.map(slot => {
      const item = plan.items.find(item => item.meal_slot === slot.key || item.meal_slot === slot.label)
      return {...slot, name:item?String(item.name):'', ingredient:item?String(item.ingredient_name || item.ingredient_id):'', quantity:item?String(item.quantity):'', unit:item?String(item.unit):'份'}
    })
    setMeals(next); setExpanded(next.filter(meal=>meal.name||meal.key==='lunch').map(meal=>meal.key)); setDraft(null); setCopyCandidate(null); setView('editor'); setError(''); setNotice('已复制这份菜单。')
  }

  return <div className="workspace plan-workspace"><section className="workspace-main">
    <h1>饮食计划</h1>
    <div className="review-view-switch" role="group" aria-label="计划内容"><button aria-pressed={view==='editor'} disabled={busy || checkingDraft} onClick={()=>setView('editor')}>编辑安排</button><button aria-pressed={view==='saved'} disabled={busy || checkingDraft} onClick={()=>setView('saved')}>已保存的计划</button></div>
    {copyCandidate&&<section ref={copyPromptRef} tabIndex={-1} className="review-card"><h2>用这份安排替换当前草稿？</h2><p>当前填写内容将被带入的计划替换。已保存的计划保持不变。</p><div className="button-row"><button onClick={()=>copy(copyCandidate)}>使用这份计划</button><button className="secondary" onClick={()=>setCopyCandidate(null)}>保留当前草稿</button></div></section>}
    {view==='saved'?<SavedPlans userId={userId} onCopy={plan=>{if(meals.some(meal=>meal.name.trim()))setCopyCandidate(plan);else copy(plan)}}/>:<>
    {!draft && <div className="plan-form">
      <label htmlFor="plan-date">计划日期</label><input id="plan-date" type="date" disabled={busy || checkingDraft || Boolean(draftError)} value={startDate} onChange={e => { invalidate(); setStartDate(e.target.value) }} />
      <label className="inventory-unknown"><input type="checkbox" checked={alternative} disabled={busy || checkingDraft || Boolean(draftError)} onChange={event=>setAlternative(event.target.checked)}/> 仅存为备选</label>
      <div className="meal-sections">{meals.map((meal, i) => <section className="meal-section" key={meal.key}>
        <button className="meal-toggle" type="button" aria-expanded={expanded.includes(meal.key)} aria-controls={`plan-${meal.key}`} disabled={busy || checkingDraft || Boolean(draftError)} onClick={() => setExpanded(current => current.includes(meal.key) ? current.filter(key => key !== meal.key) : [...current, meal.key])}>
          <span>{meal.label}</span><span>{meal.name.trim() || (expanded.includes(meal.key) ? '收起' : '添加')}<span aria-hidden="true">{expanded.includes(meal.key) ? ' −' : ' ＋'}</span></span>
        </button>
        <fieldset className="meal-row" id={`plan-${meal.key}`} hidden={!expanded.includes(meal.key)} disabled={busy || checkingDraft || Boolean(draftError)}><legend className="sr-only">{meal.label}</legend>
          <label className="meal-name">餐食<input aria-label={`${meal.label}名称`} value={meal.name} onChange={e => update(i, 'name', e.target.value)} placeholder="例如：番茄鸡蛋面" /></label>
          <label className="meal-ingredient">主要食材<input aria-label={`${meal.label}食材`} value={meal.ingredient} onChange={e => update(i, 'ingredient', e.target.value)} placeholder="可选，用于采购清单" /></label>
          <label>数量<input aria-label={`${meal.label}数量`} inputMode="decimal" value={meal.quantity} onChange={e => update(i, 'quantity', e.target.value)} placeholder="例如：1" /></label>
          <label>单位<select aria-label={`${meal.label}单位`} value={meal.unit} onChange={e => update(i, 'unit', e.target.value)}>{['份', '个', 'g', 'kg', 'ml', 'l', '件', '包', '瓶'].map(unit => <option key={unit}>{unit}</option>)}</select></label>
        </fieldset>
      </section>)}</div>
      <button onClick={preview} disabled={busy || checkingDraft || Boolean(draftError)}>{busy ? '正在处理…' : '预览计划'}</button>
    </div>}
    {notice && <p className="notice" role="status">{notice}</p>}
    {error && <p className="error" role="alert">{error}</p>}
    {checkingDraft && <p className="busy-note" role="status">正在恢复计划…</p>}{draftError && <div className="error-state"><p className="error" role="alert">{draftError}</p><button onClick={()=>setDraftAttempt(value=>value+1)}>重新读取当前计划</button><button onClick={()=>{setDraft(null);setDraftError('');setNotice('已清除失效预览，填写内容保留，请重新预览。')}}>保留填写，重新预览</button></div>}
    {draft && draft.status !== 'draft' && <button className="plain-btn" onClick={()=>copy(draft)}>编辑这份安排</button>}
    {draft && !checkingDraft && !draftError && <section className="review-card" aria-label="计划预览">
      <p className="eyebrow">{draft.status === 'confirmed' ? '已保存' : '核对后再保存'}</p>
      <h2>{draft.status === 'confirmed' ? '已保存计划' : draft.status === 'draft' ? '预览计划' : '这份计划已有更新'}</h2>
      <p>{draft.start_date} · {draft.items.length} 个餐次</p>
      <ul className="plan-summary">{draft.items.map(item => <li key={String(item.item_id)}><span>{slots.find(slot => slot.key === item.meal_slot)?.label ?? String(item.meal_slot)} · {String(item.name)}</span><strong>{String(item.quantity)}{String(item.unit)}</strong></li>)}</ul>
      {draft.status === 'draft' && <p>{draft.alternative?'这份备选只会保存，不会成为当前安排。':'已有安排的餐次，可在保存时选择保留或替换。'}</p>}
      {draft.status === 'draft' && conflicts.length > 0 && <section className="review-card" aria-label="逐餐替换选择"><h3>这些餐次已有安排</h3>{conflicts.map(conflict => <fieldset className="meal-row" key={conflict.item_id}><legend>{conflict.meal_date} · {slots.find(slot=>slot.key===conflict.meal_slot || slot.label===conflict.meal_slot)?.label ?? conflict.meal_slot}</legend><p>当前：{conflict.current_name}；新计划：{draft.items.find(item=>item.item_id===conflict.item_id)?.name}</p><label><input type="radio" name={`replace-${conflict.item_id}`} checked={slotDecisions[conflict.item_id]==='keep'} onChange={()=>setSlotDecisions(current=>({...current,[conflict.item_id]:'keep'}))}/> 保留当前安排</label><label><input type="radio" name={`replace-${conflict.item_id}`} checked={slotDecisions[conflict.item_id]==='replace'} onChange={()=>setSlotDecisions(current=>({...current,[conflict.item_id]:'replace'}))}/> 替换为新安排</label></fieldset>)}</section>}
      {draft.status === 'draft' ? <div className="button-row"><button disabled={busy || checkingDraft || Boolean(draftError) || (conflicts.length > 0 && conflicts.some(conflict=>!slotDecisions[conflict.item_id]))} onClick={confirm}>{draft.alternative?'保存备选计划':conflicts.length ? '按选择保存并生效' : '确认计划'}</button><button className="secondary" disabled={busy || checkingDraft || Boolean(draftError)} onClick={cancel}>取消预览</button></div> : draft.status === 'confirmed' && draft.alternative ? <><p>备选计划当前不生效。</p><button disabled={busy} onClick={()=>run(async()=>{let found=await api.planConflicts(draft.plan_id);if(found.length){setConflicts(found);setSlotDecisions({});return}setDraft(await api.planActivate(draft.plan_id,{}));setActiveSlots(await api.planActiveSlots(draft.plan_id))})}>设为当前安排</button>{conflicts.length>0&&<><section className="review-card"><h3>选择要替换的餐次</h3>{conflicts.map(conflict=><fieldset className="meal-row" key={conflict.item_id}><legend>{conflict.meal_date} · {slots.find(slot=>slot.key===conflict.meal_slot)?.label ?? conflict.meal_slot}</legend><p>当前：{conflict.current_name}；备选：{draft.items.find(item=>item.item_id===conflict.item_id)?.name}</p><label><input type="radio" name={`activate-${conflict.item_id}`} checked={slotDecisions[conflict.item_id]==='keep'} onChange={()=>setSlotDecisions(current=>({...current,[conflict.item_id]:'keep'}))}/> 保留当前安排</label><label><input type="radio" name={`activate-${conflict.item_id}`} checked={slotDecisions[conflict.item_id]==='replace'} onChange={()=>setSlotDecisions(current=>({...current,[conflict.item_id]:'replace'}))}/> 替换为备选</label></fieldset>)}</section><button disabled={busy||conflicts.some(conflict=>!slotDecisions[conflict.item_id])} onClick={()=>run(async()=>{setDraft(await api.planActivate(draft.plan_id,Object.fromEntries(conflicts.map(conflict=>[conflict.item_id,slotDecisions[conflict.item_id]]))));setActiveSlots(await api.planActiveSlots(draft.plan_id));setConflicts([]);setNotice('已按选择更新当前安排。')})}>按选择激活</button></>}</> : draft.status === 'confirmed' && draft.start_date === startDate ? (currentSlots.length === 0 ? <p className="notice">这份计划的餐次已被后续计划替换，当前不生效。</p> : <><p>已生效餐次：{currentSlots.length}</p>{currentSlots.some(slot=>slot.eligibility_status==='needs_recheck')&&<p role="status">忌口或过敏信息有变化，请重新核对这几餐。</p>}<ShoppingPanel key={`${draft.plan_id}:${startDate}`} planId={draft.plan_id}/></>) : draft.status === 'confirmed' ? <p>日期已经改变。请重新预览新的安排；已有餐次来源会保留。</p> : <p>这份计划已取消。请在“已保存的计划”中选择一份计划。</p>}
    </section>}
    </>}
  </section></div>
}
