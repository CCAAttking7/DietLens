import { useState } from 'react'
import { api, type ShoppingItem, type ShoppingList } from '../lib/api'

export function ShoppingPanel({planId}:{planId:string}) {
  const [list,setList]=useState<ShoppingList|null>(null)
  const [items,setItems]=useState<ShoppingItem[]|null>(null)
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  async function updateItem(item:ShoppingItem, changes:Record<string,unknown>) {
    if(!list)return
    setBusy(true);setError('')
    try {
      await api.shoppingItemUpdate(list.list_id,item.item_id,changes)
      setItems(await api.shoppingDiff(list.list_id))
    }catch(e){setError(e instanceof Error?e.message:'清单状态暂时无法保存')}finally{setBusy(false)}
  }
  async function generate() {
    if(busy)return
    setBusy(true);setError('');setItems(null)
    try {
      const next=await api.shoppingList(planId)
      setList(next)
      setItems(await api.shoppingDiff(next.list_id))
    }catch(e){setError(e instanceof Error?e.message:'采购清单暂时不可用')}finally{setBusy(false)}
  }
  return <section className="shopping-panel" aria-label="采购与库存核对">
    <button className="primary-action secondary" disabled={busy} onClick={generate}>{busy?'正在核对库存…':list?'重新核对库存':'生成采购清单'}</button>
    {error&&<p className="error" role="alert">{error}</p>}
    {items&&<div className="shopping-results"><h3>采购清单</h3><p>库存按已生效餐次和批次有效期顺序只读核对。采购状态不会改动库存数量。</p>
      <div className="workbench">{items.map(item=><div className="shopping-row" key={item.item_id}><div><strong>{item.name}</strong><p>计划需要 {item.quantity}{item.unit}{item.adjustment?` · 手动调整 ${item.adjustment}${item.unit}`:''}</p><label>调整数量<input key={`${item.item_id}:${item.adjustment}`} aria-label={`调整${item.name}采购数量`} type="number" step="any" defaultValue={item.adjustment} onBlur={event=>{const value=Number(event.target.value);if(Number.isFinite(value)&&value!==item.adjustment)void updateItem(item,{adjustment:value})}}/></label></div><div><strong>{item.needed==null?'库存情况未知':item.needed>0?`还需 ${item.needed}${item.unit}`:'库存已覆盖'}</strong><label>采购<select value={item.purchase_status} onChange={event=>void updateItem(item,{purchase_status:event.target.value})}><option value="todo">待采购</option><option value="in_progress">采购中</option><option value="done">已购买</option></select></label><label>准备<select value={item.preparation_status} onChange={event=>void updateItem(item,{preparation_status:event.target.value})}><option value="todo">未准备</option><option value="in_progress">准备中</option><option value="done">已准备</option></select></label></div></div>)}</div>
      {items.length>0&&items.every(item=>item.needed===0)&&<p className="notice">当前可核实库存已覆盖这份计划，暂时无需采购。</p>}
    </div>}
  </section>
}
