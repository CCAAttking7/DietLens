import { useEffect, useRef, useState } from 'react'
import { api, type Profile, type Task } from '../lib/api'
import { clearSessionDrafts } from '../lib/useSessionDraft'
import { ChevronRight } from 'lucide-react'
import { sections, summarize, type PreferenceEditor, type PreferenceSection } from '../lib/preferences'
import { StatusPill } from './StatusPill'

type Props = {userId:string;onSignOut?:()=>Promise<void>;profile:Profile|null;onEditProfile:(section:PreferenceEditor)=>void;onDataDeleted:()=>void;onResume:(task:Task)=>void|Promise<void>}
const message=(error:unknown,fallback:string)=>error instanceof Error?error.message:fallback
function updatedAt(value?:string) {
  if(!value)return ''
  const date=new Date(value)
  return Number.isNaN(date.getTime())?'':new Intl.DateTimeFormat('zh-CN',{month:'long',day:'numeric',hour:'2-digit',minute:'2-digit'}).format(date)
}
function taskSummary(task:Task) {
  if(task.meal_choice) return '选了' + task.meal_choice.name
  if(task.linked_objects?.chosen_food) return '选了' + String(task.linked_objects.chosen_food)
  const selected=task.candidates?.find(candidate=>candidate.action_id===task.selected_action_id)
  if(selected)return selected.behavior
  const linked=(task as any).linked_objects?.meal_record
  if(linked)return `${String(linked.name)} · ${linked.quantity==null?'份量未知':`${linked.quantity}${linked.unit}`}`
  if(String(task.task_type)==='plan' && (task as any).linked_objects?.plan_id)return '已保存的餐食安排，可继续查看或调整'
  if(String(task.task_type)==='reflect')return '阶段回顾与下一步调整'
  return Array.isArray(task.context?.options)?task.context.options.map(String).join('、'):'尚未填写餐食'
}
function taskKind(task:Task) {
  return ({quick_log:'快速记录', plan:'安排计划', explore:'查资料', reflect:'回顾', micro_action:'选餐',meal_choice:'选餐'} as Record<string,string>)[String(task.task_type)] ?? '未完成事项'
}

export function SettingsScreen({userId,profile,onSignOut,onEditProfile,onDataDeleted,onResume}:Props) {
  const [tab, setTab] = useState<'profile'|'recent'|'data'>('profile')
  const [recent,setRecent]=useState<Task[]>([])
  const [recentLoading,setRecentLoading]=useState(true)
  const [recentError,setRecentError]=useState('')
  const [recentAttempt,setRecentAttempt]=useState(0)
  const [resumeError,setResumeError]=useState('')
  const [taskId,setTaskId]=useState('')
  const [task,setTask]=useState<Task|null>(null)
  const [lookupError,setLookupError]=useState('')
  const [busy,setBusy]=useState('')
  const [dataError,setDataError]=useState('')
  const [notice,setNotice]=useState('')
  const [deleteOpen,setDeleteOpen]=useState(false)
  const deleteCancelRef=useRef<HTMLButtonElement>(null)
  const deleteTriggerRef=useRef<HTMLButtonElement>(null)
  useEffect(()=>{
    if(!deleteOpen)return
    const previous=document.activeElement as HTMLElement|null
    const focusTarget=deleteCancelRef.current
    focusTarget?.focus()
    const onKeyDown=(event:KeyboardEvent)=>{
      if(event.key==='Escape'&&!busy){event.preventDefault();setDeleteOpen(false);return}
      if(event.key!=='Tab')return
      const dialog=document.querySelector<HTMLElement>('.confirm-modal')
      if(!dialog)return
      const items=Array.from(dialog.querySelectorAll<HTMLElement>('button:not([disabled]),[href],input:not([disabled])'))
      if(!items.length)return
      const first=items[0],last=items[items.length-1]
      if(event.shiftKey&&document.activeElement===first){event.preventDefault();last.focus()}
      else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first.focus()}
    }
    document.addEventListener('keydown',onKeyDown)
    return()=>{document.removeEventListener('keydown',onKeyDown);if(previous?.isConnected)previous.focus()}
  },[deleteOpen,busy])
  useEffect(()=>{
    let active=true;setRecentLoading(true);setRecentError('')
    api.recentTasks(userId).then(result=>{if(active)setRecent(result)}).catch(e=>{if(active)setRecentError(message(e,'最近的餐次暂时无法读取'))}).finally(()=>{if(active)setRecentLoading(false)})
    return()=>{active=false}
  },[userId,recentAttempt])
  async function resume(selected:Task) {
    if(busy)return
    setBusy(`resume:${selected.task_id}`);setResumeError('')
    try{onResume(await api.task(selected.task_id))}catch(e){setResumeError(message(e,'暂时无法恢复，请重试'))}finally{setBusy('')}
  }
  async function lookup() {
    if(busy||!taskId.trim())return
    setBusy('lookup');setLookupError('');setTask(null)
    try{setTask(await api.task(taskId.trim()))}catch(e){setLookupError(message(e,'找不到这餐记录，或它不属于当前账号'))}finally{setBusy('')}
  }
  async function exportData() {
    if(busy)return
    setBusy('export');setDataError('');setNotice('')
    try{
      const payload=await api.exportData(userId)
      const url=URL.createObjectURL(new Blob([JSON.stringify(payload,null,2)],{type:'application/json'}))
      const anchor=document.createElement('a');anchor.href=url;anchor.download=`dietlens-${userId}-export.json`;anchor.click()
      window.setTimeout(()=>URL.revokeObjectURL(url),1000)
      setNotice('已生成本地导出文件。')
    }catch(e){setDataError(message(e,'导出暂时不可用'))}finally{setBusy('')}
  }
  async function deleteData() {
    if(busy)return
    setBusy('delete');setDataError('');setNotice('')
    try{await api.deleteData(userId);clearSessionDrafts(userId);setDeleteOpen(false);onDataDeleted()}catch(e){setDataError(message(e,'删除暂时不可用'))}finally{setBusy('')}
  }
  async function signOut() {
    if(busy)return
    setBusy('signout');setDataError('')
    try{await onSignOut?.()}catch{setDataError('退出未完成，请重试。')}finally{setBusy('')}
  }
  return <div className="workspace settings-workspace"><section className="workspace-main">
    <h1>设置</h1>
    <div className="review-view-switch" role="group" aria-label="设置内容">
      {([['profile','饮食偏好'],['recent','最近餐次'],['data','账户与数据']] as const).map(([id,title])=>
        <button key={id} aria-pressed={tab===id} onClick={()=>setTab(id)}>{title}</button>)}
    </div>
    {tab==='profile' && <section className="setting-list" aria-label="饮食偏好">
      {!profile && <button className="primary-action" onClick={()=>onEditProfile('welcome')}>设置饮食偏好</button>}
      {(Object.keys(sections) as PreferenceSection[]).map(section=>
        <button className="setting-edit" key={section} onClick={()=>onEditProfile(section)}>
          <strong>{sections[section]}</strong><span>{summarize(profile, section)}</span><ChevronRight size={18}/>
        </button>)}
    </section>}
    {tab==='recent' && <><section className="settings-card" aria-label="最近餐次">
      {recentLoading?<p role="status">正在读取最近餐次…</p>:recentError?<div className="error-state"><p className="error" role="alert">{recentError}</p><button onClick={()=>setRecentAttempt(value=>value+1)}>重新读取最近餐次</button></div>:recent.length?<div className="recent-tasks">{recent.map(item=><button key={item.task_id} disabled={Boolean(busy)} onClick={()=>resume(item)}>
        <span className="recent-task-copy"><strong><span className="task-kind">{taskKind(item)}</span>{String(item.context?.meal || item.linked_objects?.meal || (item.task_type==='meal_choice'?'这顿饭':'未填写餐次'))}</strong><span>{taskSummary(item)}</span>{item.updated_at&&<time dateTime={item.updated_at}>{updatedAt(item.updated_at)}</time>}</span>
        {item.meal_choice?<span className="status">可补记</span>:<StatusPill state={item.state}/>}<span aria-hidden="true">{busy===`resume:${item.task_id}`?'…':'↗'}</span>
      </button>)}</div>:<p>还没有餐次记录。</p>}
      {resumeError&&<p className="error" role="alert">{resumeError}</p>}
    </section>
    <details className="settings-card recovery-details"><summary>用记录码查找</summary><p>仅在有记录码时使用，只能读取当前账号的数据。</p>
      <form className="search-form" onSubmit={e=>{e.preventDefault();void lookup()}}><input disabled={Boolean(busy)} aria-label="任务 ID" value={taskId} onChange={e=>{setTaskId(e.target.value);setTask(null);setLookupError('')}} placeholder="粘贴记录码" maxLength={128}/><button type="submit" disabled={Boolean(busy)||!taskId.trim()}>{busy==='lookup'?'查找中…':'查找'}</button></form>
      {lookupError&&<p className="error" role="alert">{lookupError}</p>}
      {task&&<div className="lookup-result"><h3>{String(task.context?.meal??'待补充的餐次')}</h3><p>{taskSummary(task)}</p><StatusPill state={task.state}/><div className="button-row"><button disabled={Boolean(busy)} onClick={()=>resume(task)}>继续这一餐</button></div></div>}
    </details></>}
    {tab==='data' && <section className="settings-card" aria-label="数据管理"><h2>你的数据</h2><p>下载饮食偏好、计划和用餐记录（JSON）。</p>
      <div className="button-row"><button onClick={exportData} disabled={Boolean(busy)}>{busy==='export'?'正在准备导出…':'导出数据'}</button><button ref={deleteTriggerRef} className="secondary" onClick={()=>setDeleteOpen(true)} disabled={Boolean(busy)}>删除全部数据</button>{onSignOut&&<button className="secondary" onClick={signOut} disabled={Boolean(busy)}>{busy==='signout'?'正在退出…':'退出登录'}</button>}</div>
      {notice&&<p className="notice" role="status">{notice}</p>}{dataError&&<p className="error" role="alert">{dataError}</p>}
    </section>}
  </section>
  {deleteOpen&&<div className="confirm-modal-layer" role="presentation" onClick={()=>!busy&&setDeleteOpen(false)}><section className="confirm-modal" role="dialog" aria-modal="true" aria-labelledby="delete-title" aria-describedby="delete-description" onClick={e=>e.stopPropagation()}><p className="eyebrow">关键操作 · 需要确认</p><h2 id="delete-title">删除当前账号的全部数据？</h2><p id="delete-description">档案、计划、餐食记录和本页草稿都会被清除。此操作无法撤回。</p><div className="button-row"><button ref={deleteCancelRef} className="secondary" onClick={()=>setDeleteOpen(false)} disabled={Boolean(busy)}>先保留</button><button className="danger-action" onClick={()=>void deleteData()} disabled={Boolean(busy)}>{busy==='delete'?'正在删除…':'确认删除'}</button></div></section></div>}
  </div>
}
