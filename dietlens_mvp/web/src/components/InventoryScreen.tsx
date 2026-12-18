import { useEffect, useRef, useState } from 'react'
import { api, ApiError } from '../lib/api'
import { useSessionDraft } from '../lib/useSessionDraft'

type Item = { inventory_id: string; ingredient_id: string; name: string; quantity: number|null; unit: string; version:number; expires_on:string|null; quantity_band:string|null }
const emptyForm = { inventory_id: '', ingredient_id: '', name: '', quantity: '', unit: 'g', version:1, expires_on:'', quantityUnknown:false }
const units = ['g', 'kg', 'ml', 'l', '个', '份', '件', '包', '瓶']

export function InventoryScreen({ userId }: { userId: string }) {
  const [items, setItems] = useState<Item[]>([])
  const [form, setForm] = useSessionDraft(`${userId}:inventory-input`, emptyForm)
  const [error, setError] = useState('')
  const [loadError, setLoadError] = useState('')
  const [loading, setLoading] = useState(true)
  const [attempt, setAttempt] = useState(0)
  const [saving, setSaving] = useState(false)
  const [saved, setSaved] = useState(false)
  const [conflict,setConflict] = useState(false)
  const [latest,setLatest] = useState<Item|null>(null)
  const [checking,setChecking] = useState(false)
  const [activeNeeds,setActiveNeeds] = useState<Array<Record<string,any>>>([])
  const quantityRef = useRef<HTMLInputElement>(null)
  const formRef = useRef<HTMLFormElement>(null)
  useEffect(() => {
    let active = true
    setLoading(true); setLoadError('')
    api.inventory(userId).then(result => { if (active) setItems(result as Item[]) })
      .catch(e => { if (active) setLoadError(e instanceof Error ? e.message : '库存暂时不可用') })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [userId, attempt])
  useEffect(() => { api.activePlanSummary(userId).then(setActiveNeeds).catch(() => setActiveNeeds([])) }, [userId, attempt])
  function edit(item: Item) {
    setForm({ ...item, quantity: item.quantity == null ? '' : String(item.quantity), expires_on:item.expires_on ?? '', quantityUnknown:item.quantity == null }); setError(''); setSaved(false)
    setConflict(false);setLatest(null)
    formRef.current?.scrollIntoView({ block: 'nearest' }); quantityRef.current?.focus()
  }
  async function save() {
    if (saving || loading || loadError || conflict) return
    setError(''); setSaved(false)
    const name = form.name.trim(), quantity = Number(form.quantity)
    if (!name) { setError('请填写食材名称'); return }
    if (!form.quantityUnknown && (!form.quantity.trim() || !Number.isFinite(quantity) || quantity < 0)) { setError('数量必须是大于或等于 0 的数字，或选择“数量未知”'); quantityRef.current?.focus(); return }
    setSaving(true)
    try {
      const item = await api.inventoryUpsert({ inventory_id: form.inventory_id || `web-${userId}-${crypto.randomUUID()}`, user_id: userId, ingredient_id: form.ingredient_id || name, name, quantity:form.quantityUnknown?null:quantity, quantity_band:form.quantityUnknown?'unknown':null, unit: form.unit, expires_on:form.expires_on||null, version:form.version??1 }) as Item
      setItems(current => [...current.filter(existing => existing.inventory_id !== item.inventory_id), item])
      setForm(emptyForm); setSaved(true)
      api.activePlanSummary(userId).then(setActiveNeeds).catch(() => {})
    } catch (e) {
      if(e instanceof ApiError && e.code==='version_conflict') {setConflict(true);setError('这项食材已在别处更新。请先读取最新余量，再决定保留哪一个数量。')}
      else setError(e instanceof Error ? e.message : '库存保存失败')
    } finally { setSaving(false) }
  }
  async function checkLatest() {
    if(checking)return
    setChecking(true);setLatest(null)
    try {
      const result=await api.inventory(userId) as Item[];setItems(result)
      const item=result.find(item=>item.inventory_id===form.inventory_id)
      if(!item)throw new Error('这条记录已被移除，请取消调整后重新添加。')
      setLatest(item)
    }catch(e){setError(e instanceof Error?e.message:'无法读取最新余量，请重试')}finally{setChecking(false)}
  }
  return <div className="workspace inventory-workspace"><section className="workspace-main">
    <h1>食材库存</h1>
    <p className="lede">生成采购清单时，会先算上家里已有的食材。</p>
    <form ref={formRef} className="inventory-form" onSubmit={e => { e.preventDefault(); void save() }}>
      {form.inventory_id && <p className="inventory-edit-note">正在调整：{items.find(item => item.inventory_id === form.inventory_id)?.name ?? form.name}</p>}
      <label className="inventory-name">食材名称<input disabled={saving || Boolean(form.inventory_id)} aria-label="食材名称" value={form.name} onChange={e => { setSaved(false); setForm({ ...form, name: e.target.value }) }} placeholder="例如：燕麦、鸡蛋" /></label>
      <label className="inventory-unknown"><input type="checkbox" disabled={saving} checked={form.quantityUnknown??false} onChange={e=>setForm({...form,quantityUnknown:e.target.checked,quantity:e.target.checked?'':form.quantity})}/> 不确定数量</label>
      <label>数量<input ref={quantityRef} disabled={saving || Boolean(form.quantityUnknown)} aria-label="库存数量" inputMode="decimal" value={form.quantity} onChange={e => { setSaved(false); setForm({ ...form, quantity: e.target.value }) }} placeholder="例如：500" /></label>
      <label>单位<select disabled={saving || Boolean(form.inventory_id)} aria-label="库存单位" value={form.unit} onChange={e => { setSaved(false); setForm({ ...form, unit: e.target.value }) }}>{[...new Set([...units, form.unit])].map(unit => <option key={unit}>{unit}</option>)}</select></label>
      <label>到期日（选填）<input type="date" disabled={saving} value={form.expires_on??''} onChange={e=>setForm({...form,expires_on:e.target.value})}/></label>
      <button type="submit" disabled={saving || loading || conflict || checking || Boolean(loadError) || (!form.quantityUnknown && !form.quantity.trim()) || !form.name.trim()}>{saving ? '正在保存…' : form.inventory_id ? '保存调整' : '添加食材'}</button>
      {form.inventory_id && <button className="secondary" type="button" disabled={saving || checking} onClick={() => { setForm(emptyForm); setError(''); setSaved(false);setConflict(false);setLatest(null) }}>取消调整</button>}
    </form>
    {error && <p className="error" role="alert">{error}</p>}{saved && <p className="notice" role="status">库存已更新。</p>}
    {conflict&&<section className="review-card" aria-label="库存版本核对">{latest?<><h2>核对这次调整</h2><p>最新记录：{latest.name} · {latest.quantity ?? '未知'}{latest.unit}</p><p>你的填写：{form.quantityUnknown?'数量未知':`${form.quantity}${form.unit}`}</p><div className="button-row"><button disabled={checking} onClick={()=>edit(latest)}>改用最新余量</button><button className="secondary" disabled={checking} onClick={()=>{setForm({...latest,quantity:form.quantity,expires_on:form.expires_on??'',quantityUnknown:form.quantityUnknown});setConflict(false);setLatest(null);setError('')}}>保留我的数量</button></div><p className="field-help">保留填写后，还需要点击“保存调整”才会写入。</p></>:<button disabled={checking} onClick={checkLatest}>{checking?'正在读取最新余量…':'读取最新余量'}</button>}</section>}
    {loading && <p className="busy-note" role="status">正在读取手边食材…</p>}
    {loadError && <div className="error-state"><p className="error" role="alert">{loadError}</p><button onClick={() => setAttempt(value => value + 1)}>重新读取清单</button></div>}
    {!loading && !loadError && <div className="inventory-list">{items.length ? <><p className="result-summary">{items.length} 个库存批次 · {items.filter(item => item.quantity != null && item.quantity > 0).length} 个有已知余量</p>{items.map(item => <div className="inventory-item" key={item.inventory_id}><div><strong>{item.name}</strong><p>{item.quantity==null?'数量未知':`${item.quantity}${item.unit}${item.quantity === 0 ? ' · 已用完' : ''}`}{item.expires_on?` · 有效期至 ${item.expires_on}`:' · 有效期未知'}</p></div><button type="button" aria-label={`调整${item.name}`} disabled={saving} onClick={() => edit(item)}>调整</button></div>)}</> : <p className="result-summary">还没添加食材。</p>}</div>}
    {activeNeeds.length>0&&<section className="review-card"><h2>当前计划的库存参考</h2><p>这是所有未来生效餐次的只读汇总；生成某份清单时，系统按餐次顺序分配库存，不会自动扣减。</p>{activeNeeds.map(item=><p key={`${item.ingredient_id}-${item.unit}`}>{item.name} · {item.needed==null?'库存数量未知':`还需 ${item.needed}${item.unit}`} · {item.meal_slots.length} 个餐次</p>)}</section>}
  </section></div>
}
