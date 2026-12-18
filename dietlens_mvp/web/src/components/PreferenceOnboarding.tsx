import { useEffect, useRef, useState } from 'react'
import { ArrowLeft, ArrowRight, Check, ChevronDown, X } from 'lucide-react'
import type { Profile } from '../lib/api'
import { choices, labelOf, savePreferences, sections, steps, type PreferenceEditor } from '../lib/preferences'
import { Sprout } from './TableArt'

type Props = {
  userId: string
  profile: Profile | null
  editor: PreferenceEditor
  onClose: () => void
  onSaved: (profile: Profile, message: string) => void
}
type Multi = 'cuisine_preferences' | 'flavor_preferences' | 'dining_habits'
type Single = 'guidance_style' | 'eating_pace' | 'snack_trigger' | 'goal'
const split = (value: string) => value.split(/[、,，\n]/).map(s => s.trim()).filter(Boolean)
const titles = {
  tastes: '平时爱吃哪一口？', habits: '你平常怎么吃？', behavior: '说说你的吃饭习惯',
  restrictions: '有什么要避开的吗？', consent: '记忆与提醒',
}

function Options({label, entries, selected, toggle, multiple}: {
  label: string; entries: Record<string, string>; selected: string[]; toggle: (key:string) => void; multiple?: boolean
}) {
  return <fieldset className="choice-set"><legend>{label}{multiple && <small>多选</small>}</legend>
    <div>{Object.entries(entries).map(([key,title]) =>
      <button key={key} type="button" aria-pressed={selected.includes(key)} onClick={() => toggle(key)}>
        {selected.includes(key) && <Check size={15} aria-hidden/>}{title}
      </button>)}</div>
  </fieldset>
}

export function PreferenceOnboarding({userId, profile, editor, onClose, onSaved}: Props) {
  const ref = useRef<HTMLDialogElement>(null)
  const [expanded, setExpanded] = useState(Boolean(profile?.cuisine_preferences?.some(key=>key in choices.regional)))
  const [index, setIndex] = useState(0)
  const welcome = editor === 'welcome'
  const section = welcome ? steps[index] : editor
  const last = !welcome || index === steps.length - 1
  const [changes, setChanges] = useState<Partial<Profile>>({})
  const [status, setStatus] = useState(!profile?.confirmed_fields?.includes('allergies') ? '' : profile.allergies?.length ? 'has' : 'none')
  const [allergies, setAllergies] = useState(profile?.allergies?.join('、') ?? '')
  const [avoids, setAvoids] = useState(profile?.hard_avoids?.join('、') ?? '')
  const [dislikes, setDislikes] = useState(profile?.dislikes?.join('、') ?? '')
  const [consent, setConsent] = useState(Boolean(profile?.consents?.review_history))
  const [remind,setRemind] = useState(Boolean(profile?.consents?.reminders))
  const [memory,setMemory] = useState(profile?.consents?.history ?? true)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const current = {...profile, ...changes}
  useEffect(() => {
    const dialog = ref.current!
    dialog.showModal()
    return () => dialog.close()
  }, [])
  useEffect(() => {
    ref.current?.querySelector('h2')?.focus({preventScroll: true})
    ref.current?.querySelector('.pref-body')?.scrollTo(0,0)
    setError('')
  }, [section])

  function multi(field: Multi, label: string, regional = false) {
    const selected = current[field] ?? []
    return <Options label={label} entries={regional ? choices.regional : choices[field]} selected={selected}
      multiple toggle={key => {
        const excluded = ['open_to_anything', key === 'regular' ? 'irregular' : key === 'irregular' ? 'regular' : '']
        const next = selected.includes(key) ? selected.filter(x => x !== key) :
          key === 'open_to_anything' ? [key] : [...selected.filter(x => !excluded.includes(x)), key]
        setChanges({...changes, [field]: next})
      }}/>
  }
  function single(field: Single, label: string) {
    return <Options label={label} entries={choices[field]} selected={[current[field] ?? '']}
      toggle={value => setChanges({...changes, [field]: current[field] === value ? null : value})}/>
  }
  async function save() {
    if (busy) return
    const patch = {...changes}
    const consents: Record<string,boolean> = {}
    if (section === 'consent' && consent !== Boolean(profile?.consents?.review_history)) consents.review_history = consent
    if (section === 'consent' && remind !== Boolean(profile?.consents?.reminders)) consents.reminders = remind
    if (section === 'consent' && memory !== (profile?.consents?.history ?? true)) consents.history = memory
    if (section === 'restrictions') {
      if (status === 'has' && !split(allergies).length) {
        setError('请填写过敏食物，或先跳过这一项。')
        return
      }
      if (status) patch.allergies = status === 'has' ? split(allergies) : []
      if (avoids !== (profile?.hard_avoids ?? []).join('、')) patch.hard_avoids = split(avoids)
      if (dislikes !== (profile?.dislikes ?? []).join('、')) patch.dislikes = split(dislikes)
    }
    for (const key of Object.keys(patch) as Array<keyof Profile>) {
      const value = patch[key]
      const empty = value == null || (Array.isArray(value) && !value.length)
      if ((key !== 'allergies' && empty && !profile?.confirmed_fields?.includes(key)) ||
          (JSON.stringify(value) === JSON.stringify(profile?.[key]) && profile?.confirmed_fields?.includes(key))) delete patch[key]
    }
    if (!Object.keys(patch).length && !Object.keys(consents).length) { onClose(); return }
    setBusy(true); setError('')
    try {
      const saved = await savePreferences(userId, profile, patch, consents)
      const favorite = [...saved.flavor_preferences ?? [], ...saved.cuisine_preferences ?? []].find(x => x !== 'open_to_anything')
      const note = favorite ? '记住啦，下次优先看看' + labelOf(favorite) + (favorite in choices.flavor_preferences ? '口的菜。' : '。') : '好，记下啦。'
      onSaved(saved, welcome ? note : sections[section] + '已更新')
    } catch (e) {
      setError(e instanceof Error ? e.message : '没有保存成功，请再试一次。')
      setBusy(false)
    }
  }

  return <dialog className="pref-dialog" ref={ref} aria-labelledby="pref-title"
    onCancel={event => {event.preventDefault(); if (!busy) onClose()}}>
    <div className="pref-head">
      <Sprout/>
      {welcome && <div className="progress-seeds" aria-label={sections[section]}>
        {steps.map((step,i) => <span key={step} data-on={i <= index}/>)}
      </div>}
      <button className="icon-btn" disabled={busy} onClick={onClose} aria-label="关闭偏好设置"><X size={20}/></button>
    </div>
    <section className="pref-body" key={section}>
      <h2 tabIndex={-1} id="pref-title">{titles[section]}</h2>
      {section === 'tastes' && <>
        {multi('cuisine_preferences', '常吃的菜系')}
        <details className="regional" open={expanded} onToggle={e=>setExpanded(e.currentTarget.open)}>
          <summary>细选八大菜系 <ChevronDown size={16}/></summary>
          {multi('cuisine_preferences', '中式菜系', true)}
        </details>
        {multi('flavor_preferences','喜欢的口味')}
      </>}
      {section === 'habits' && <>
        {multi('dining_habits','平常的习惯')}
        {single('goal', '最近想试试什么？')}
        {!welcome && <label>其他目标<input maxLength={100} value={current.goal && !(current.goal in choices.goal) ? current.goal : ''}
          onChange={e=>setChanges({...changes, goal:e.target.value || null})} placeholder="写下自己的目标"/></label>}
      </>}
      {section === 'behavior' && <>
        {single('eating_pace', '吃饭的速度')}
        {single('snack_trigger', '什么时候最想吃零食？')}
        {single('guidance_style', '看着菜单拿不定主意时…')}
      </>}
      {section === 'restrictions' && <>
        <Options label="有食物过敏吗？" entries={{none:'没有已知过敏',has:'有过敏食物',...(!profile?.confirmed_fields?.includes('allergies') ? {later:'先不填'} : {})}}
          selected={[status]} toggle={key => {setError('');setStatus(key === 'later' ? '' : key)}}/>
        {status === 'has' && <label>过敏食物<input value={allergies} onChange={e=>setAllergies(e.target.value)} placeholder="比如花生、虾"/></label>}
        <label>除了过敏，还有什么不吃的？ <small>选填</small><input value={avoids} onChange={e=>setAvoids(e.target.value)} placeholder="比如猪肉、动物内脏"/></label>
        <label>不爱吃的食物 <small>选填</small><input value={dislikes} onChange={e=>setDislikes(e.target.value)} placeholder="比如香菜、苦瓜"/></label>
      </>}
      {section === 'consent' && <>
        <label className="check-line"><input type="checkbox" checked={memory} onChange={e=>setMemory(e.target.checked)}/>选餐时参考以前的反馈</label>
        <label className="check-line"><input type="checkbox" checked={remind} onChange={e=>setRemind(e.target.checked)}/>在首页提醒我临期食材和之前的约定</label>
        <label className="check-line"><input type="checkbox" checked={consent} onChange={e => setConsent(e.target.checked)}/>汇总我的用餐记录，生成饮食回顾</label>
        <p>关闭后，原来的记录仍会保留。</p>
      </>}
    </section>
    {error && <p className="notice" role="alert">{error}</p>}
    <footer>
      {welcome && index > 0 && <button className="plain-btn" disabled={busy} onClick={()=>setIndex(index-1)}><ArrowLeft size={16}/>返回</button>}
      {!welcome && <button className="plain-btn" onClick={onClose} disabled={busy}>取消</button>}
      {welcome && !last && <button className="plain-btn skip" onClick={()=>{
        const fields = [['cuisine_preferences','flavor_preferences'], ['dining_habits','goal'], ['eating_pace','snack_trigger','guidance_style']][index]
        setChanges(Object.fromEntries(Object.entries(changes).filter(([key])=>!fields.includes(key))))
        setIndex(index+1)
      }}>跳过</button>}
      <button className="primary-action" disabled={busy} onClick={()=>last ? void save() : setIndex(index+1)}>
        {busy ? '正在保存…' : last ? (welcome ? '保存偏好' : '保存') : '继续'}{!last && <ArrowRight size={17}/>}
      </button>
    </footer>
  </dialog>
}
