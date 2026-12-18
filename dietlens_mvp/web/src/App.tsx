import { useEffect, useRef, useState } from 'react'
import { loadTool } from './components/ToolLoader'
import { api, setAccessToken, type Profile, type Task } from './lib/api'
import { getSupabase } from './lib/supabase'
import type { Session, SupabaseClient } from '@supabase/supabase-js'
import './styles/tokens.css'
import { clearSessionDrafts, writeSessionDraft, removeSessionDraft } from './lib/useSessionDraft'
import { useScreen, screenLabels, type Screen } from './lib/useScreen'
import { CalendarDays, ChartNoAxesColumn, Ellipsis, NotebookPen, Refrigerator, ScanLine, Settings, Soup, X } from 'lucide-react'
import { Sprout } from './components/TableArt'
import { CareScreen } from './components/CareScreen'
import type { PreferenceEditor } from './lib/preferences'
import { PreferenceOnboarding } from './components/PreferenceOnboarding'

const SettingsScreen = loadTool(async () => { const module = await import('./components/SettingsScreen'); return {default: module.SettingsScreen} }, '设置')
const FoodScreen = loadTool(async () => { const module = await import('./components/FoodScreen'); return {default: module.FoodScreen} }, '食品资料')
const PlanScreen = loadTool(async () => { const module = await import('./components/PlanScreen'); return {default: module.PlanScreen} }, '饮食计划')
const InventoryScreen = loadTool(async () => { const module = await import('./components/InventoryScreen'); return {default: module.InventoryScreen} }, '食材库存')
const WorkbenchScreen = loadTool(async () => { const module = await import('./components/WorkbenchScreen'); return {default: module.WorkbenchScreen} }, '饮食回顾')

const demoUserId = 'web-demo-user'
const navIcons = { care: Soup, plan: CalendarDays, food: ScanLine, inventory: Refrigerator, workbench: ChartNoAxesColumn, settings: Settings }
const mainPages: Screen[] = ['care','plan','food','inventory','workbench']

export default function App() {
  const [screen, setScreen] = useScreen()
  const [recordingMeal, setRecordingMeal] = useState(false)
  const [mobileMore, setMobileMore] = useState(false)
  const [editor, edit] = useState<PreferenceEditor | null>(null)
  const [profile, setProfile] = useState<Profile | null>(null)
  const [invite, setInvite] = useState(false)
  const [toast, setToast] = useState('')
  useEffect(() => {
    if (!toast) return
    const timeout = window.setTimeout(()=>setToast(''), 3500)
    return () => window.clearTimeout(timeout)
  }, [toast])
  const [profileReady, setProfileReady] = useState(false)
  const [workspaceRevision, setWorkspaceRevision] = useState(0)
  const [session, setSession] = useState<Session | null>(null)
  const [supabase, setSupabase] = useState<SupabaseClient | null>(null)
  const [authReady, setAuthReady] = useState(false)
  const [authMode, setAuthMode] = useState<'demo' | 'supabase' | null>(null)
  const [startupError, setStartupError] = useState('')
  const [startupAttempt, setStartupAttempt] = useState(0)
  const [profileError, setProfileError] = useState('')
  const [profileOwner, setProfileOwner] = useState('')
  const previousUser = useRef<string | null>(null)
  useEffect(() => {
    let active = true
    setStartupError('')
    api.status().then(status => {
      if (active) {
        if (!['demo', 'supabase'].includes(status.auth_mode)) throw new Error('服务配置暂时不可用。')
        setAuthMode(status.auth_mode)
      }
    }).catch(e => { if (active) setStartupError(e instanceof Error ? e.message : '暂时无法连接服务。') })
    return () => { active = false }
  }, [startupAttempt])
  useEffect(() => {
    if (!authMode) return
    if (authMode === 'demo') { setSession(null); setAccessToken(null); setAuthReady(true); return }
    let active = true
    let receivedEvent = false
    let unsubscribe: (() => void) | undefined
    const applySession = (next: Session | null) => {
      if (!active) return
      const nextId = next?.user.id ?? null
      if (previousUser.current && previousUser.current !== nextId) {
        clearSessionDrafts(previousUser.current)
        edit(null); setToast(''); setMobileMore(false); setRecordingMeal(false)
        setScreen('care'); setWorkspaceRevision(value => value + 1)
      }
      previousUser.current = nextId
      setSession(next); setAccessToken(next?.access_token ?? null); setAuthReady(true)
    }
    getSupabase().then(client => {
      if (!active) return
      if (!client) { setStartupError('登录服务尚未配置，请检查前端 Supabase 配置。'); return }
      setSupabase(client)
      const { data: listener } = client.auth.onAuthStateChange((_event, next) => { receivedEvent = true; applySession(next) })
      unsubscribe = () => listener.subscription.unsubscribe()
      return client.auth.getSession().then(({data,error}) => {
        if (active && !receivedEvent) {
          if (error) setStartupError('无法恢复登录状态，请重试。')
          else applySession(data.session)
        }
      })
    }).catch(() => { if (active) setStartupError('登录服务暂时未能加载，请检查网络后重试。') })
    return () => { active = false; unsubscribe?.() }
  }, [authMode, startupAttempt])
  const userId = authMode === 'supabase' ? session?.user.id ?? '' : demoUserId
  const dismissedKey = 'dietlens:' + userId + ':dismissed'
  function dismiss() {
    setInvite(false)
    try { sessionStorage.setItem(dismissedKey, 'true') } catch { /* Optional for subsequent page loads. */ }
  }
  useEffect(() => {
    if (!authReady || !userId) return
    let active = true
    setProfileReady(false); setProfileError('')
    api.profile(userId).then(profile => { if (active) { setProfile(profile); setInvite(false) } }).catch(e => {
      if (!active) return
      if (e instanceof Error && e.message === 'profile_not_found') {
        setProfile(null)
        try { setInvite(!sessionStorage.getItem(dismissedKey)) } catch { setInvite(true) }
      }
      else setProfileError(e instanceof Error ? e.message : '档案暂时无法读取。')
    }).finally(() => { if (active) { setProfileReady(true); setProfileOwner(userId) } })
    return () => { active = false }
  }, [authReady, userId, startupAttempt])
  const signOut = async () => { if (supabase) { const { error } = await supabase.auth.signOut(); if (error) throw error; clearSessionDrafts(userId); setWorkspaceRevision(value => value + 1) } }
  const navigateTo = (next: Screen) => { setMobileMore(false); setRecordingMeal(false); setScreen(next) }
  const mainRef = useRef<HTMLDivElement>(null)
  useEffect(() => {
    document.title = screenLabels[screen] + ' · DietLens'
    mainRef.current?.scrollTo(0,0)
    setMobileMore(false)
  }, [screen])
  if (startupError) return <main className="auth-shell"><section className="auth-card"><h1>暂时未能连接</h1><p className="error" role="alert">{startupError}</p><div className="button-row"><button className="primary-action" onClick={() => setStartupAttempt(value => value + 1)}>重新连接</button><button className="primary-action secondary" onClick={() => window.location.reload()}>重新载入页面</button></div></section></main>
  if (!authReady) return <main className="loading-shell"><span className="spinner" /><p role="status">正在准备你的空间…</p></main>
  if (authMode === 'supabase' && !session && supabase) return <AuthScreen client={supabase} />
  if (!profileReady || profileOwner !== userId) return <main className="loading-shell"><span className="spinner" /><p role="status">正在读取饮食档案…</p></main>
  if (profileError) return <main className="auth-shell"><section className="auth-card"><h1>档案暂时无法读取</h1><p className="error" role="alert">{profileError}</p><div className="button-row"><button className="primary-action" onClick={() => setStartupAttempt(value => value + 1)}>重新读取</button>{session && <button className="primary-action secondary" onClick={() => signOut().catch(() => setProfileError('退出未完成，请稍后重试。'))}>重新登录</button>}</div></section></main>
  const resumeTask = async (task: Task) => {
    if (task.task_type === 'quick_log' && task.pending_record) {
      const record = task.pending_record as Record<string, any>
      writeSessionDraft(`${userId}:actual-meal-draft`, { fields: { meal_date: String(record.meal_date ?? ''), meal_slot: String(record.meal_slot ?? 'lunch'), name: String(record.name ?? ''), quantity: record.quantity == null ? '' : String(record.quantity), unit: String(record.unit ?? '份') }, editing: null, preview: { ...record }, quickTaskId: task.task_id, open: true })
      setRecordingMeal(true); setScreen('workbench'); setWorkspaceRevision(value => value + 1)
    } else if (task.task_type === 'plan' && task.linked_objects?.plan_id) {
      try {
        const plan = await api.plan(String(task.linked_objects.plan_id))
        writeSessionDraft(`${userId}:plan-preview`, plan)
      } catch { /* The plan page can show the saved list if the preview is unavailable. */ }
      setScreen('plan'); setWorkspaceRevision(value => value + 1)
    } else if (task.task_type === 'reflect') {
      setScreen('workbench'); setWorkspaceRevision(value => value + 1)
    } else if (task.task_type === 'explore') {
      setScreen('food'); setWorkspaceRevision(value => value + 1)
    } else {
      for (const field of ['current-turn','meal-receipt','meal-intent','meal-messages','meal-message','meal-slot','meal-options','meal-priority','meal-flavor','meal-budget','meal-coaching','meal-feedback-note','action-performed-at']) removeSessionDraft(`${userId}:${field}`)
      writeSessionDraft(`${userId}:meal-task`, task)
      setScreen('care'); setWorkspaceRevision(value => value + 1)
    }
  }
  function navButton(item: Screen) {
    const Icon = navIcons[item]
    return <button key={item} aria-current={screen === item ? 'page' : undefined} onClick={() => navigateTo(item)}>
      <Icon aria-hidden size={20} strokeWidth={1.8}/>{screenLabels[item]}
    </button>
  }
  function saved(value: Profile, message: string) {
    setProfile(value); edit(null); dismiss(); setToast(message)
  }
  function logFood(name: string) {
    const now = new Date()
    const meal_date = `${now.getFullYear()}-${String(now.getMonth()+1).padStart(2,'0')}-${String(now.getDate()).padStart(2,'0')}`
    const hour = now.getHours()
    const meal_slot = hour < 10 ? 'breakfast' : hour < 15 ? 'lunch' : 'dinner'
    writeSessionDraft(`${userId}:actual-meal-draft`, { fields: { meal_date, meal_slot, name, quantity: '', unit: '份' }, editing: null, preview: null, open: true })
    writeSessionDraft(`${userId}:review-view`, 'journal')
    setRecordingMeal(true); setScreen('workbench')
  }
  return <main className="product-shell">
    <aside className="sidebar">
      <button className="brand" onClick={()=>navigateTo('care')}><Sprout/>DietLens</button>
      <nav className="side-nav" aria-label="主要页面">{mainPages.map(navButton)}</nav>
      <div className="sidebar-bottom">
        {session?.user.email && <span>{session.user.email}</span>}
        {navButton('settings')}
      </div>
    </aside>
    <nav className="mobile-nav" aria-label="移动端主要页面">
      {navButton('care')}{navButton('plan')}{navButton('workbench')}
      <button aria-expanded={mobileMore} aria-current={['food','inventory','settings'].includes(screen)?'page':undefined} onClick={()=>setMobileMore(true)}>
        <Ellipsis size={20}/>更多
      </button>
    </nav>
    {mobileMore && <div className="mobile-more-sheet" onClick={()=>setMobileMore(false)} onKeyDown={e=>{if(e.key==='Escape')setMobileMore(false)}}>
      <nav aria-label="更多页面" onClick={e=>e.stopPropagation()}>
        {navButton('food')}{navButton('inventory')}{navButton('settings')}
        <button autoFocus onClick={()=>setMobileMore(false)}>取消</button>
      </nav>
    </div>}
    <section className="main-stage">
      {screen === 'care' && <header className="stage-header">
        <time>{new Intl.DateTimeFormat('zh-CN',{month:'long',day:'numeric',weekday:'long'}).format(new Date())}</time>
        <button className="record-btn" onClick={()=>{setRecordingMeal(true); setScreen('workbench')}}><NotebookPen size={18}/>记一餐</button>
      </header>}
      <div className="main-content" ref={mainRef} key={userId + ':' + workspaceRevision}>
        <div className="care-content" hidden={screen !== 'care'}>
          <CareScreen userId={userId} profile={profile} onProfile={saved} onWorkbench={()=>navigateTo('workbench')}
            onInventory={()=>navigateTo('inventory')} onPlan={()=>navigateTo('plan')} onSetup={()=>edit('restrictions')} onStart={dismiss}
            onJournal={()=>{writeSessionDraft(userId+':review-view','journal');navigateTo('workbench')}}
            onRecord={()=>{setRecordingMeal(true);setScreen('workbench')}} visible={screen==='care'}/>
        </div>
        {screen==='plan' && <PlanScreen userId={userId}/>}
        {screen==='food' && <FoodScreen key={profile?.version} userId={userId} profileVersion={profile?.version ?? 0} onEditProfile={()=>edit('restrictions')} onLogFood={logFood}/>}
        {screen==='inventory' && <InventoryScreen userId={userId}/>}
        {screen==='workbench' && <WorkbenchScreen key={profile?.version} userId={userId} initialRecording={recordingMeal} onEditConsent={()=>edit('consent')} onStartAction={()=>navigateTo('care')}/>}
        {screen==='settings' && <SettingsScreen userId={userId} profile={profile} onResume={resumeTask} onEditProfile={edit}
          onDataDeleted={()=>{setProfile(null);setToast('数据已清空');navigateTo('care');setInvite(true);setWorkspaceRevision(n=>n+1)}}
          onSignOut={authMode==='supabase' && session ? signOut : undefined}/>}
      </div>
      {invite && !editor && screen === 'care' && !toast && <aside className="welcome-toast" aria-label="初次见面">
        <Sprout/><span>嗨，你喜欢吃什么？</span>
        <button className="invite-action" onClick={()=>{dismiss();edit('welcome')}}>设置偏好</button>
        <button className="icon-btn" aria-label="稍后再说" title="稍后再说" onClick={dismiss}><X size={17}/></button>
      </aside>}
    </section>
    {toast && <div className="save-toast" role="status"><Sprout/>{toast}</div>}
    {editor && <PreferenceOnboarding userId={userId} profile={profile} editor={editor} onClose={()=>edit(null)} onSaved={saved}/>}
  </main>
}

function AuthScreen({client}: {client: SupabaseClient}) {
  const [email, setEmail] = useState('')
  const [sent, setSent] = useState(false)
  const [busy, setBusy] = useState(false)
  const [cooldown, setCooldown] = useState(0)
  const [error, setError] = useState('')
  useEffect(() => {
    if (!cooldown) return
    const timer = window.setTimeout(() => setCooldown(value => value - 1), 1000)
    return () => window.clearTimeout(timer)
  }, [cooldown])
  const submit = async () => {
    if (!email.trim() || busy || cooldown) return
    setBusy(true); setError('')
    try {
      const { error: authError } = await client.auth.signInWithOtp({ email: email.trim(), options: { emailRedirectTo: window.location.origin } })
      if (authError) throw authError
      setSent(true); setCooldown(60)
    } catch { setError('登录链接暂时无法发送，请检查网络或稍后重试。') }
    finally { setBusy(false) }
  }
  return <main className="auth-shell"><section className="auth-card"><p className="eyebrow">DietLens · 私人空间</p><h1>登录 DietLens</h1><p className="lede">用邮箱接收登录链接。</p>{sent ? <div><div className="notice" role="status">登录链接已发送到 {email}。请在当前浏览器中打开邮件里的链接。</div><p className="field-help">没有收到？可以检查垃圾邮件，或稍后重新发送。</p><div className="button-row"><button className="primary-action" disabled={busy || cooldown > 0} onClick={submit}>{cooldown ? `${cooldown} 秒后可重发` : '重新发送'}</button><button className="primary-action secondary" onClick={() => { setSent(false); setError('') }}>修改邮箱</button></div></div> : <form className="composer" onSubmit={e => { e.preventDefault(); void submit() }}><label htmlFor="auth-email">邮箱</label><input id="auth-email" type="email" required value={email} onChange={e=>setEmail(e.target.value)} placeholder="you@example.com" autoComplete="email"/><button type="submit" disabled={busy || !email.trim() || cooldown > 0}>{busy ? '正在发送…' : cooldown ? `${cooldown} 秒后可重发` : '发送登录链接'}</button></form>}{error && <p className="error" role="alert">{error}</p>}</section></main>
}
