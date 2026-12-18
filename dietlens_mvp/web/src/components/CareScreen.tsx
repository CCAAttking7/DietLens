import { useEffect, useRef, useState } from 'react'
import { ArrowUp, ArrowUpRight, ArrowLeft, ChevronRight, ListPlus, Pencil, RotateCcw } from 'lucide-react'
import { api, type Task, type Profile, type MealPriority, type CompanionTurn, type Opportunity, type TaskEvent, type MealChoice } from '../lib/api'
import { useSessionDraft } from '../lib/useSessionDraft'
import { choices } from '../lib/preferences'
import { TableArt } from './TableArt'

type Props = {
  onJournal: () => void
  userId: string; profile: Profile | null; visible: boolean
  onProfile:(value:Profile,message:string)=>void; onInventory: () => void; onRecord: () => void; onWorkbench: () => void; onPlan: () => void; onStart: () => void; onSetup: () => void
}
type Intent = { entities?: {meal?:string; options?:string[]}; manual?:boolean }
const today = () => {
  const d = new Date()
  return [d.getFullYear(), String(d.getMonth()+1).padStart(2,'0'), String(d.getDate()).padStart(2,'0')].join('-')
}
const slots: Record<string,string> = {breakfast:'早餐',lunch:'午餐',dinner:'晚餐'}
const mealDate = (date:string) => date === today() ? '今天' : date
const quick = ['午餐吃鸡肉饭还是番茄面？', '刚吃了碗热汤面']
const priorities = [['convenience','省点事'], ['taste','合口味'], ['undecided','都行']] as const
const feedbackLabels = { complete:'做到了', partial:'做了一部分', not_done:'没做', unknown:'不确定' }
const reasons:Record<string,string> = {queue:'排队或赶时间',social:'临时聚餐',transient:'那会儿没胃口',salty:'口味太咸',dislike:'一直不太喜欢',unknown:'不确定'}
const eventNames: Record<string,string> = {
  'task.created':'开始选餐', 'candidates.generated':'查看建议', 'action.decision_saved':'选定餐食',
  'action.feedback_saved':'提交反馈', 'action.feedback_corrected':'修改反馈', 'action.reminder_sent':'设置提醒',
}

export function CareScreen({userId, profile, visible, onProfile, onInventory, onWorkbench, onPlan, onSetup, onRecord, onJournal, onStart}: Props) {
  const [message, setMessage] = useSessionDraft(`${userId}:meal-message`, '')
  const composerRef = useRef<HTMLTextAreaElement>(null)
  const [messages, setMessages] = useSessionDraft<Array<{ role: 'user' | 'assistant'; text: string }>>(`${userId}:meal-messages`, [])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [retry,setRetry] = useState(false)
  const [task, setTask] = useSessionDraft<Task | null>(`${userId}:meal-task`, null)
  const [intent, setIntent] = useSessionDraft<Intent | null>(`${userId}:meal-intent`, null)
  const [meal, setMeal] = useSessionDraft(`${userId}:meal-slot`, '')
  const [options, setOptions] = useSessionDraft(`${userId}:meal-options`, '')
  const [feedbackNote, setFeedbackNote] = useSessionDraft(`${userId}:meal-feedback-note`, '')
  const [feedbackPerformedAt, setFeedbackPerformedAt] = useSessionDraft(`${userId}:action-performed-at`, today())
  const [correctionOpen, setCorrectionOpen] = useState(false)
  const [taskEvents, setTaskEvents] = useState<TaskEvent[]>([])
  const [resumeTask, setResumeTask] = useState<Task | null>(null)
  const [todayPlanItems, setTodayPlanItems] = useState<Array<Record<string,any>>>([])
  const [priority, setPriority] = useSessionDraft<MealPriority>(userId + ':meal-priority', 'undecided')
  const [flavor, setFlavor] = useSessionDraft(userId + ':meal-flavor', '')
  const [budget, setBudget] = useSessionDraft(userId + ':meal-budget', '')
  const [trackCoaching, setTrackCoaching] = useSessionDraft<boolean>(userId + ':meal-coaching', false)
  const [showBoth, setShowBoth] = useState(false)
  const [readAttempt, setReadAttempt] = useState(0)
  const mealOptions = options.split(/[、，,；;]/).map(v=>v.trim()).filter(Boolean)
  const hasAllergiesInfo = profile?.confirmed_fields?.includes('allergies')
  const askFirst = profile?.guidance_style === 'ask_first'
  const selected = task?.candidates?.find(c => c.action_id === task.selected_action_id)
  const last = selected?.feedback_history?.at(-1)
  const completed = Boolean(task && ['feedback','review','done'].includes(task.state))
  const [turn,setTurn] = useSessionDraft<CompanionTurn|null>(userId+':current-turn', null)
  const [reason,setReason] = useState('')
  const [feedbackOpen,setFeedbackOpen] = useState(false)
  const [inspect,setInspect] = useState(false)
  const [recordName,setRecordName] = useState('')
  const [recordDate,setRecordDate] = useState(today())
  const [recordMeal,setRecordMeal] = useState('')
  const [receipt,setReceipt] = useSessionDraft(userId+':meal-receipt','')
  const [pending,setPending] = useState<MealChoice[]>([])
  const [pendingError,setPendingError] = useState(false)
  const [pendingAttempt,setPendingAttempt] = useState(0)
  const [editingChoice,setEditingChoice] = useState(false)
  const [opportunity,setOpportunity] = useState<Opportunity|null>(null)
  const isChoice = task?.context?.coaching === false || task?.task_type === 'meal_choice'
  const choice = task ? task.meal_choice : turn?.choice
  const initial = !intent && !turn && !receipt && (!task || task.state==='created')
  const thread = !intent && !initial
  const timeline = useRef<HTMLDivElement>(null)
  useEffect(()=>{
    if (!visible || !initial || !opportunity?.id || message || busy || pending.length) return
    const id = opportunity.id
    const timer = window.setTimeout(()=>{void api.acknowledge(userId,id,'shown').catch(()=>{})},1200)
    return ()=>window.clearTimeout(timer)
  },[userId,visible,initial,opportunity?.id,Boolean(message),busy,pending.length])
  useEffect(()=>{
    if(!visible || !initial || message || busy) return
    let active=true
    const refresh=()=>{
      if(document.hidden)return
      api.opportunity(userId).then(value=>{ if(active)setOpportunity(value) }).catch(()=>{if(active)setOpportunity(null)})
    }
    refresh()
    const timer=window.setInterval(refresh,60000)
    document.addEventListener('visibilitychange',refresh)
    return ()=>{active=false;window.clearInterval(timer);document.removeEventListener('visibilitychange',refresh)}
  },[userId,visible,initial,Boolean(message),busy,profile?.version])
  useEffect(()=>{
    if (!timeline.current || !thread) return
    timeline.current.scrollTop=timeline.current.scrollHeight
  },[thread, messages.length, turn, receipt, feedbackOpen, task?.state, editingChoice])
  useEffect(()=>{
    if (!visible || !initial) return
    let active=true
    const refresh=()=>{
      if (document.hidden) return
      api.pendingMeals(userId).then(items=>{if(active){setPending(items);setPendingError(false)}}).catch(()=>{if(active)setPendingError(true)})
    }
    refresh()
    const timer=window.setInterval(refresh,60000)
    document.addEventListener('visibilitychange',refresh)
    return ()=>{active=false;window.clearInterval(timer);document.removeEventListener('visibilitychange',refresh)}
  },[userId,visible,initial,pendingAttempt])
  useEffect(()=>{
    setEditingChoice(false)
    if (turn?.kind!=='record' && !choice) return
    const d=new Date()
    if(turn?.yesterday)d.setDate(d.getDate()-1)
    setRecordName(turn?.food || choice?.name || '')
    setRecordDate(choice?.date ?? [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-'))
    const slot=turn?.meal || choice?.meal || ''
    const hour=new Date(choice?.at ?? Date.now()).getHours()
    setRecordMeal(slots[slot] ?? (Object.values(slots).includes(slot)?slot:hour<10?'早餐':hour<15?'午餐':'晚餐'))
  },[turn,choice?.task_id])

  useEffect(() => {
    if (task) { setResumeTask(null); return }
    let active = true
    api.recentTasks(userId).then(items => {
      if (!active) return
      const pending = items.find(item => item.task_type === 'micro_action' && item.state==='awaiting_confirmation')
      setResumeTask(pending ?? null)
    }).catch(() => { if (active) setResumeTask(null) })
    return () => { active = false }
  }, [userId, task?.task_id])
  useEffect(() => {
    if (!visible) return
    let active = true
    api.plans(userId).then(async plans => {
      const current = plans.filter(plan => plan.status === 'confirmed' && !plan.alternative)
      const references = await Promise.all(current.map(plan => api.planActiveSlots(plan.plan_id)))
      if (!active) return
      const items = current.flatMap((plan, index) => references[index].filter(ref => ref.meal_date === today() && ref.effective_to == null).flatMap(ref => {
        const item = plan.items.find(entry => entry.item_id === ref.plan_item_id)
        return item ? [{...item, plan_id: plan.plan_id, eligibility_status: ref.eligibility_status}] : []
      }))
      setTodayPlanItems(items)
    }).catch(() => { if (active) setTodayPlanItems([]) })
    return () => { active = false }
  }, [userId, visible, profile?.version])
  useEffect(() => {
    if (!task || !['feedback', 'review', 'done'].includes(task.state)) return
    const selected = task.candidates?.find(candidate => candidate.action_id === task.selected_action_id)
    const latest = selected?.feedback_history?.at(-1)
    if (!latest) return
    if(!turn?.note)setFeedbackNote(latest.note ?? '')
    if (latest.performed_at) setFeedbackPerformedAt(latest.performed_at)
  }, [task?.task_id, task?.version, task?.state])
  useEffect(() => {
    if (!task?.task_id || !completed) { setTaskEvents([]); return }
    let active = true
    api.taskEvents(task.task_id).then(events => { if (active) setTaskEvents(events) }).catch(() => { if (active) setTaskEvents([]) })
    return () => { active = false }
  }, [task?.task_id, task?.version])
  useEffect(() => {
    if (!task?.task_id) return
    let active = true
    setBusy(true); setError('')
    api.task(task.task_id).then(current => {
      if (!active) return
      setTask(current)
      if (current.state !== 'created' && current.state !== 'awaiting_confirmation') setIntent(null)
    }).catch(e => {
      if (!active) return
      if (e instanceof Error && e.message === 'task_not_found') {
        setTask(null); setIntent(null); setMessages([]); setTurn(null)
      } else setError('读取失败，请重试。')
    }).finally(()=>{if (active) setBusy(false)})
    return ()=>{ active = false }
  },[userId, readAttempt])

  async function run(action: () => Promise<Task>) {
    if (busy) return
    setBusy(true); setError('')
    try {
      const current = await action()
      setTask(current); setCorrectionOpen(false); setFeedbackOpen(false); setShowBoth(false)
    } catch (e) { setError(e instanceof Error ? e.message : '没能保存，请再试一次。') }
    finally { setBusy(false) }
  }
  function home() {
    setTurn(null);setReason('');setReceipt('');setInspect(false);setFeedbackOpen(false);setOpportunity(null)
    setTask(null); setIntent(null); setMessages([]); setMeal(''); setOptions(''); setMessage('')
    setFeedbackNote(''); setFeedbackPerformedAt(today()); setPriority('undecided'); setBudget('');setFlavor(''); setTrackCoaching(false)
    setCorrectionOpen(false); setError('');setRetry(false)
  }
  async function send(text = message.trim(), command = false) {
    if (busy || !text) return
    onStart()
    setError(''); setBusy(true);setRetry(false)
    try {
      const context = choice ? {choice_id:choice.task_id,meal:choice.meal} : task?.selected_action_id ? undefined : turn?.draft
      const conversation = receipt ? [...messages,{role:'assistant' as const,text:receipt}] : messages
      const next = await api.turn(userId,text,context,
        command ? [] : conversation.slice(-6),command)
      const previous = conversation.slice(-10)
      setMessages([...previous,{role:'user',text},{role:'assistant',text:next.reply}])
      setTurn(next);setTask(next.task??null);setIntent(null);setMessage('')
      setFeedbackOpen(next.kind==='feedback');setCorrectionOpen(next.kind==='feedback' && next.task?.state!=='adopted')
      setReason(next.reason==='unknown'?'':next.reason??'');setFeedbackNote(next.note??'');setFeedbackPerformedAt(today());setShowBoth(false)
      setReceipt('');setInspect(false)
    } catch (e) {
      if(!command){setMessage(text);setRetry(true)}
      setError(e instanceof Error?e.message:'这次没收到回复，可以再发一次。')
    }
    finally {setBusy(false)}
  }
  async function saveRecord(){
    if(!recordName.trim()||!recordMeal||!recordDate||busy)return
    setBusy(true);setError('')
    try {
      if (choice) {
        await api.resolveMeal(choice,{meal_date:recordDate,meal:recordMeal,name:recordName.trim()})
        setPending(items=>items.filter(row=>row.task_id!==choice.task_id))
      } else {
        const draft=await api.quickLogPreview({user_id:userId,meal_date:recordDate,meal_slot:recordMeal,name:recordName.trim()})
        await api.quickLogConfirm(draft.task.task_id,draft.record,'turn-'+draft.task.task_id)
      }
      setReceipt('记好了，'+recordMeal+'吃了'+recordName.trim()+'。');setTurn(null);setTask(null)
    }catch(e){setError(e instanceof Error?e.message:'没能记下这顿饭，请再试一次。')}
    finally{setBusy(false)}
  }
  async function skipRecord() {
    if(busy)return
    setBusy(true);setError('')
    try {
      if (choice) {
        await api.resolveMeal(choice)
        setPending(items=>items.filter(row=>row.task_id!==choice.task_id))
      }
      setTurn(null);setTask(null);setReceipt('这次不记。')
    } catch(e){setError(e instanceof Error?e.message:'请再试一次。')}
    finally{setBusy(false)}
  }
  function manual(){
    onStart()
    setRetry(false)
    void run(async()=>{
      const created=await api.createTask({user_id:userId})
      setIntent({manual:true});setTurn(null)
      return created
    })
  }
  async function respond(item:Opportunity, outcome:string) {
    if(!item.id||busy)return
    setError('');setBusy(true)
    try{
      await api.acknowledge(userId,item.id,outcome)
      setOpportunity(null)
      if(outcome==='open' && item.task_id){setTask(await api.task(item.task_id));setFeedbackOpen(true)}
      if(outcome==='open' && item.kind==='inventory')onInventory()
      if(outcome==='open' && item.kind==='preference')onProfile(await api.profile(userId),'记下了，以后会少推荐这道菜。')
      if(outcome==='open' && item.kind==='compact')onProfile(await api.profile(userId),'以后先给你看一道。')
    }catch{setOpportunity(null);setError('这条提醒已更新。')}
    finally{setBusy(false)}
  }
  function editMeal(current: Task) {
    const context = current.context
    setMeal(String(context?.meal ?? ''))
    setOptions(Array.isArray(context?.options) ? context.options.join('、') : '')
    setFlavor(String(context?.flavor ?? ''));setBudget(String(context?.budget ?? '')); setPriority((context?.priority as MealPriority) || 'undecided'); setTrackCoaching(Boolean(context?.coaching))
    setIntent({}); setError('')
  }
  function compare() {
    if (!task || !meal.trim() || !mealOptions.length || busy) return
    if (!hasAllergiesInfo) {onSetup(); return}
    if (mealOptions.length > 20) {setError('一次最多比较 20 道菜。');return}
    void run(async()=>{
      const current = task.state === 'stopped' ? await api.createTask({user_id:userId}) : task
      const result = await api.confirmContext(current, meal.trim(), mealOptions, priority, budget ? Number(budget) : undefined, flavor || undefined, trackCoaching)
      setTurn(null); setMessages([]); setInspect(false)
      setIntent(null); setMessage(''); setFeedbackNote(''); setFeedbackPerformedAt(today())
      return result
    })
  }
  const single = profile?.guidance_style === 'one_recommendation' && !showBoth
  const quoted = /[¥￥元]/.test(options)
  const stale = task?.context?.profile_version !== profile?.version
  const revise = () => {
    if (task?.state === 'awaiting_confirmation') { setIntent(null); return }
    setIntent(null); setMessages([]); setError(''); setTask(null)
    requestAnimationFrame(()=>composerRef.current?.focus())
  }
  const composer = <form className="meal-input" onSubmit={e=>{e.preventDefault();void send()}}>
    <textarea ref={composerRef} rows={thread?1:2} maxLength={4000} value={message} onChange={e=>{
      setMessage(e.target.value)
      if(retry){setError('');setRetry(false)}
    }}
      readOnly={busy} onKeyDown={e=>{
        if(e.key!=='Enter'||e.shiftKey||e.altKey||e.ctrlKey||e.metaKey)return
        e.preventDefault()
        if(!e.nativeEvent.isComposing && e.keyCode!==229 && !e.repeat)void send()
      }} placeholder={thread?'接着聊，或者换个话题…':'选不出午饭，或是刚吃了顿好吃的？'} aria-label="说说这顿饭"/>
    <div>
      {!thread && <button type="button" className="plain-btn" disabled={busy} onClick={manual}><ListPlus size={18}/>手动选餐</button>}
      <button type="submit" className="send-btn" aria-label="发送消息" disabled={!message.trim() || busy}><ArrowUp size={23}/></button>
    </div>
  </form>
  return <section className={initial?'today-start':thread?'today-flow conversation':'today-flow'}>
    {initial && <>
      <TableArt/>
      <h1>今天吃得怎么样？</h1>
      {composer}
      <div className="meal-examples">
        {quick.map(text=><button key={text} disabled={busy} onClick={()=>{setMessage(text);composerRef.current?.focus()}}>
          {text}<ArrowUpRight size={15}/>
        </button>)}
      </div>
      {pending.length>0 && !message && <div className="recent-choices">
        <p>待补记的餐食 · 选择后还需要确认实际吃了什么</p>
        {pending.map(item=><button key={item.task_id} disabled={busy} onClick={()=>{
          onStart();void run(()=>api.task(item.task_id))
        }}>
          <span>{mealDate(item.date)}{slots[item.meal] ?? item.meal}选了 <strong>{item.name}</strong></span>
          <span>补记这顿 <ChevronRight size={16}/></span>
        </button>)}
      </div>}
      {pendingError && <div className="notice" role="status">待补记餐食暂时无法读取。 <button className="plain-btn" disabled={busy} onClick={()=>setPendingAttempt(n=>n+1)}>重新读取</button></div>}
      {!pending.length && opportunity?.id && !message && <div className="opportunity">
        <span>{opportunity.text}</span>
        <button disabled={busy} onClick={()=>respond(opportunity,'open')}>{opportunity.kind==='inventory'?'看库存':opportunity.kind==='feedback'?'说说这顿':'记住偏好'}</button>
        <button className="plain-btn" disabled={busy} onClick={()=>respond(opportunity,'dismiss')}>先不了</button>
      </div>}
      {!pending.length && resumeTask && !opportunity?.id && <button className="plain-btn resume" disabled={busy} onClick={()=>void run(()=>api.task(resumeTask.task_id))}>
        <RotateCcw size={15}/>继续上次的{String(resumeTask.context?.meal ?? '选餐')}<ChevronRight size={16}/>
      </button>}
      {todayPlanItems.length > 0 && <button className="plan-today" onClick={onPlan}>
        {todayPlanItems.map(item=><span key={item.item_id}>{slots[item.meal_slot] ?? item.meal_slot}：{item.name}{item.eligibility_status==='needs_recheck'?'（待核对）':''}</span>)}
        <ChevronRight size={16}/>
      </button>}
    </>}
    {!initial && <div className="flow-nav">
      <button className="plain-btn" disabled={busy} onClick={intent ? revise : home}><ArrowLeft size={17}/>{intent?'返回':'回到今天'}</button>
      {turn && !intent && <button className="plain-btn" aria-expanded={inspect} onClick={()=>setInspect(!inspect)}>查看判断依据</button>}
    </div>}
    {intent && task && <form className="meal-form" onSubmit={e=>{e.preventDefault();compare()}}>
      <h1>{!meal && !options ? '这餐有哪些选择？' : !meal ? '准备吃哪一餐？' : !options ? '有什么菜可选？' : '这几样，怎么选？'}</h1>
      <div className="meal-fields">
        <label>餐次<input list="meal-slots" value={meal} maxLength={80} required placeholder="午餐" onChange={e=>{
          setMeal(e.target.value);setBudget('');setFlavor('');setPriority('undecided')
        }}/></label>
        <datalist id="meal-slots">{Object.values(slots).map(item=><option key={item}>{item}</option>)}</datalist>
        <label>可选餐食<input value={options} required placeholder="鸡肉饭、番茄面" onChange={e=>setOptions(e.target.value)}/></label>
      </div>
      <details className="meal-extra" open={askFirst || quoted || Boolean(budget) || undefined}>
        <summary>{askFirst ? '今天想吃什么口味？' : quoted ? '这顿有预算吗？' : '加个口味或预算'}</summary>
        <fieldset className="choice-set"><legend className="sr-only">这顿想吃的口味</legend><div>
          {Object.entries(choices.flavor_preferences).filter(([key])=>key!=='open_to_anything').map(([key,title])=>
            <button type="button" key={key} aria-pressed={flavor===key} onClick={()=>setFlavor(flavor===key?'':key)}>{title}</button>)}
        </div></fieldset>
        <div className="extra-row">
          <fieldset className="choice-set"><legend>优先考虑</legend><div>{priorities.map(([key,label])=>
            <button type="button" key={key} aria-pressed={priority===key} onClick={()=>setPriority(key)}>{label}</button>)}</div></fieldset>
          <label>这餐预算（元）<input type="number" step="0.01" min="0" placeholder="不限" value={budget} onChange={e=>setBudget(e.target.value)}/></label>
        </div>
        {budget && <p>可在菜名后标价，如「鸡肉饭 20 元」。未标价的菜会单独提示。</p>}
      </details>
      <label className="coaching-toggle">
        <input type="checkbox" checked={trackCoaching} onChange={e=>setTrackCoaching(e.target.checked)} />
        <span>作为习惯微行动跟踪（选定后可记录完成情况，计入饮食回顾）</span>
      </label>
      {!hasAllergiesInfo && <p className="notice">推荐前，想先确认你有没有食物过敏。</p>}
      <button className="primary-action" disabled={busy || !meal.trim() || !mealOptions.length}>
        {!hasAllergiesInfo ? '填写过敏情况' : profile?.guidance_style==='one_recommendation' ? '帮我选一个' : '看看建议'}
      </button>
    </form>}
    {thread && <div ref={timeline} className="thread">
      {messages.map((item,i)=><p className={'turn-'+item.role} key={i}>{item.text}</p>)}
      {inspect && turn && <aside className="inspector"><strong>{({assistant:'选餐',coach:'微行动',companion:'陪伴',analyst:'回顾'} as Record<string,string>)[turn.mode]} · {turn.source==='model'?'在线模型':'根据你的选择'}</strong>
        {turn.trace.map((line,i)=><p key={i}>{line}</p>)}
        {turn.draft && <p>{[turn.draft.meal,turn.draft.budget!=null?turn.draft.budget+' 元以内':'',turn.draft.time_limit!=null?turn.draft.time_limit+' 分钟以内':''].filter(Boolean).join(' · ')}</p>}
      </aside>}
      {turn?.kind==='allergies' && <div className="button-row">{hasAllergiesInfo?
        <button className="primary-action" disabled={busy} onClick={()=>send('继续选这顿',true)}>继续选这顿</button>:
        <button className="primary-action" disabled={busy} onClick={onSetup}>填写过敏情况</button>}</div>}
      {turn?.choices && <div className="button-row">{turn.choices.map(choice=><button key={choice} disabled={busy} onClick={()=>send(choice,choice!=='你来推荐')}>{choice}</button>)}</div>}
      {turn?.kind==='plan' && <button onClick={onPlan}>安排饮食</button>}
      {turn?.kind==='review' && <button onClick={onWorkbench}>看回顾</button>}
      {choice && !editingChoice && turn?.kind!=='record' && <section className="choice-note">
        <div className="choice-line">
          <div><p>{mealDate(choice.date)}选了</p><h2>{choice.name}</h2></div>
          <select aria-label="哪一餐" disabled={busy} value={recordMeal} onChange={e=>setRecordMeal(e.target.value)}>
            {Object.values(slots).map(k=><option key={k}>{k}</option>)}
          </select>
        </div>
        <div className="button-row">
          <button className="primary-action" disabled={busy || !recordMeal} onClick={saveRecord}>吃过了，记下这顿</button>
          <button disabled={busy} onClick={()=>setEditingChoice(true)}>吃了别的</button>
          <button className="plain-btn" disabled={busy} onClick={skipRecord}>这次不记</button>
        </div>
      </section>}
      {(turn?.kind==='record' || (choice && editingChoice)) && <div className="log-draft">
        <label>吃了什么<input value={recordName} maxLength={500} onChange={e=>setRecordName(e.target.value)}/></label>
        <div className="button-row"><input type="date" aria-label="日期" value={recordDate} onChange={e=>setRecordDate(e.target.value)}/>
          <select aria-label="哪一餐" value={recordMeal} onChange={e=>setRecordMeal(e.target.value)}><option value="">哪一餐</option>
            {Object.values(slots).map(k=><option key={k}>{k}</option>)}</select>
          <button className="primary-action" disabled={busy||!recordMeal||!recordName.trim()||!recordDate} onClick={saveRecord}>记下这顿</button>
          {choice && editingChoice && <button className="plain-btn" disabled={busy} onClick={()=>{
            setRecordName(choice.name);setRecordDate(choice.date);setEditingChoice(false)
          }}>返回</button>}
          <button className="plain-btn" onClick={skipRecord} disabled={busy}>{choice?'这次不记':'只聊聊'}</button>
        </div>
      </div>}
      {receipt && <div className="button-row"><span role="status">{receipt}</span>
        {receipt!=='这次不记。' && <button className="plain-btn" onClick={onJournal}>查看用餐记录 <ChevronRight size={16}/></button>}
      </div>}
    {!intent && task?.state === 'awaiting_confirmation' && <section>
      {!turn && <h1>这顿吃什么？</h1>}
      <button disabled={busy} className="plain-btn" onClick={()=>editMeal(task)}><Pencil size={15}/>修改餐次和选项</button>
      {stale ? <p className="notice">偏好已更新，请重新选餐。</p> : <>
        <div className="meal-offers">
          {task.candidates?.slice(0,single ? 1 : 2).map((candidate,i)=><article key={candidate.action_id}>
            <div><h2>{candidate.behavior.replace(/^选择/,'')}</h2><p>{!i || candidate.rationale !== task.candidates?.[0].rationale ? candidate.rationale : ''}</p></div>
            <button className="primary-action" disabled={busy} onClick={()=>void run(()=>api.confirm(task.task_id,i,task.version))}>{task.context?.coaching===false?'就吃这个':'试试看'}</button>
          </article>)}
        </div>
        {single && (task.candidates?.length ?? 0)>1 && <button className="plain-btn" onClick={()=>setShowBoth(true)}>看看另一个选择</button>}
        {Boolean(profile?.allergies?.length || profile?.hard_avoids?.length) && <p className="field-help">这里只能核对菜名，配料还要问一下商家。</p>}
      </>}
    </section>}
    {task && !choice && isChoice && completed && <section>
      <p>{task.linked_objects?.meal_outcome==='record'?'这顿已记过。':task.linked_objects?.meal_outcome==='dismiss'?'这次不记。':'这次选餐已结束。'}</p>
      <button className="plain-btn" onClick={onJournal}>查看用餐记录 <ChevronRight size={16}/></button>
    </section>}
    {!intent && task && !isChoice && (task.state==='adopted' || completed) && <section>
      {!(turn?.kind==='feedback' && feedbackOpen) && <h2>{completed?'记下了。':feedbackOpen?'后来怎么样了？':'好，祝你用餐愉快。'}</h2>}
      <p className="picked">{selected?.behavior.replace(/^选择/,'')}</p>
      {!isChoice && !completed && !feedbackOpen && <button className="plain-btn" onClick={()=>setFeedbackOpen(true)}>补充后来吃的情况</button>}
      {completed && last && !correctionOpen && <>
        <p>{last.performed_at}　{feedbackLabels[last.execution]}{last.note && ' · ' + last.note}</p>
        <details className="trace"><summary>查看记录</summary>
          {taskEvents.filter(item=>eventNames[item.event_type]).map((item,i)=><p key={i}>
            {eventNames[item.event_type]}　{new Date(item.timestamp).toLocaleString('zh-CN')}
          </p>)}
        </details>
      </>}
      {!isChoice && ((feedbackOpen && !completed) || correctionOpen) && <>
        <div className="meal-fields feedback-fields">
          <label>用餐日期<input type="date" value={feedbackPerformedAt} onChange={e=>setFeedbackPerformedAt(e.target.value)}/></label>
          <label>备注（选填）<input value={feedbackNote} maxLength={1000} placeholder="比如排队太久，换了一家" onChange={e=>setFeedbackNote(e.target.value)}/></label>
        </div>
        <label className="reason-select">当时的情况<select value={reason} onChange={e=>setReason(e.target.value)}>
          <option value="">选填</option>{Object.entries(reasons).map(([key,label])=><option key={key} value={key}>{label}</option>)}
        </select></label>
        <fieldset className="choice-set"><legend>{correctionOpen ? '选择新的反馈并保存' : '这次尝试得怎么样？'}</legend>
          <div>{Object.entries(feedbackLabels).map(([key,title])=>
            <button key={key} disabled={busy || !feedbackPerformedAt} onClick={()=>void run(()=>correctionOpen
              ? api.correctFeedback(task.task_id,key,feedbackNote.trim(),feedbackPerformedAt,'ui-'+Date.now(),task.version,reason||undefined)
              : api.feedback(task.task_id,key,feedbackNote.trim(),feedbackPerformedAt,reason||undefined))}>{title}</button>)}</div>
        </fieldset>
      </>}
      <div className="button-row">
        {completed && !isChoice && <button className="plain-btn" disabled={busy} onClick={()=>{
          setCorrectionOpen(!correctionOpen);setReason(last?.reason??'');setFeedbackNote(last?.note ?? '');setFeedbackPerformedAt(last?.performed_at ?? today())
        }}>{correctionOpen?'取消修改':'修改反馈'}</button>}
        {completed && !isChoice && <button className="plain-btn" onClick={onWorkbench}>饮食回顾</button>}
        {completed && !isChoice && <button className="plain-btn" onClick={onRecord}>记下实际吃的餐食</button>}
      </div>
    </section>}
    {!intent && task && ['stopped','cancelled','context','candidates'].includes(task.state) && <section>
      <h1>{task.stopped_reason === 'over_budget' ? '这几样都超预算了' : task.stopped_reason === 'no_safe_candidate' ?
        '这几样都含有你要避开的食物' : task.stopped_reason === 'no_match' ? '这几样都赶不上，或超出了预算' :
        task.stopped_reason === 'allergies_unconfirmed' ? '先确认过敏情况' : '这次选餐已结束'}</h1>
      {task.state === 'stopped' && <button className="primary-action" onClick={()=>editMeal(task)}>修改这餐</button>}
    </section>}
    </div>}
    {thread && composer}
    {busy && <p className="busy-note" role="status">稍等一下…</p>}
    {error && <div className={retry?'button-row notice':'error-state'}><span role="status">{error}</span>
      {retry ? <><button disabled={busy} onClick={()=>send()}>重试</button>
        <button disabled={busy} onClick={manual}>手动选餐</button></> :
        task && <button disabled={busy} onClick={()=>setReadAttempt(n=>n+1)}>重新读取</button>}</div>}
  </section>
}
