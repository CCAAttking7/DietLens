import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import { useSessionDraft, writeSessionDraft } from '../lib/useSessionDraft'
import { MealJournal } from './MealJournal'

function Metric({title,value,caption}:{title:string;value:string|number;caption:string}) {
  return <div className="metric"><span>{title}</span><strong>{value}</strong><p>{caption}</p></div>
}
const ratio=(value:any,pendingWindow=false)=>value?.value==null?(pendingWindow?'等待反馈':'暂无反馈'):`${Math.round(value.value*100)}%`
const slotLabel=(slot:unknown)=>({breakfast:'早餐',brunch:'早午餐',lunch:'午餐',afternoon_tea:'下午茶',dinner:'晚餐',supper:'夜宵'}[String(slot).toLowerCase()]??String(slot))
function narrative(data:any) {
  const planned = Number(data.plan?.planned_meals ?? 0)
  const recorded = Number(data.actual?.recorded_meals ?? 0)
  const adopted = Number(data.actions?.adopted ?? 0)
  const completedCount = Number(data.north_star?.value ?? 0)
  const parts = [planned && '安排了 ' + planned + ' 餐', recorded && '记录了 ' + recorded + ' 餐',
    adopted && '试了 ' + adopted + ' 个建议', completedCount && '完成了 ' + completedCount + ' 个'].filter(Boolean)
  return parts.join('，') + '。'
}

export function WorkbenchScreen({userId,onEditConsent,onStartAction,initialRecording=false}:{userId:string;onEditConsent:()=>void;onStartAction?:()=>void;initialRecording?:boolean}) {
  const [period,setPeriod]=useSessionDraft(`${userId}:review-period`,'week')
  const [view,setView]=useSessionDraft<'overview'|'journal'>(`${userId}:review-view`,initialRecording?'journal':'overview')
  const [data,setData]=useState<Record<string,any>|null>(null)
  const [error,setError]=useState('')
  const [consentRequired,setConsentRequired]=useState(false)
  const [loading,setLoading]=useState(true)
  const [attempt,setAttempt]=useState(0)
  const [copied,setCopied]=useState(false)
  useEffect(()=>{if(initialRecording)setView('journal')},[initialRecording])
  useEffect(()=>{
    if(view!=='overview')return
    let active=true;setLoading(true);setError('');setData(null);setConsentRequired(false)
    api.workbenchReview(userId,period).then(result=>{if(active)setData(result)}).catch(e=>{
      if(!active)return
      if(e instanceof Error&&e.message==='review_consent_required')setConsentRequired(true)
      else setError(e instanceof Error?e.message:'回顾暂时不可用')
    }).finally(()=>{if(active)setLoading(false)})
    return ()=>{active=false}
  },[userId,period,attempt,view])
  const empty=data&&(data.plan?.planned_meals??0)===0&&(data.actual?.recorded_meals??0)===0&&(data.actions?.adopted??0)===0
  const pendingFeedbackWindow=Boolean(data && !data.actions?.feedback_coverage?.denominator && ((data.actions?.adopted??0)>0 || (data.north_star?.value??0)>0))
  function recordPlanned(item:any, timeline:any) {
    const slot = ({早餐:'breakfast',午餐:'lunch',晚餐:'dinner'} as Record<string,string>)[String(timeline.slot)] ?? String(timeline.slot)
    writeSessionDraft(`${userId}:actual-meal-draft`, {fields:{meal_date:String(timeline.date),meal_slot:slot,name:String(item.name??''),quantity:item.quantity==null?'':String(item.quantity),unit:String(item.unit??'份'),plan_id:String(item.plan_id??''),plan_item_id:String(item.item_id??'')},editing:null,preview:null,open:true})
    setView('journal')
  }
  async function copyReview() {
    if (!data) return
    const text = [`DietLens · ${data.period?.start ?? ''} — ${data.period?.end ?? ''}`, narrative(data), ...(data.next_steps ?? []).map((item:string)=>`下一步：${item}`)].join('\n')
    let success = false
    try { await navigator.clipboard.writeText(text); success = true } catch {
      try {
        const fallback = document.createElement('textarea')
        fallback.value = text; fallback.setAttribute('readonly',''); fallback.style.position = 'fixed'; fallback.style.opacity = '0'
        document.body.appendChild(fallback); fallback.select(); success = document.execCommand('copy'); fallback.remove()
      } catch { success = false }
    }
    if (success) { setCopied(true); window.setTimeout(() => setCopied(false), 2500) } else setCopied(false)
  }
  return <div className="workspace review-workspace"><section className="workspace-main">
    <h1>饮食回顾</h1>
    <div className="review-view-switch" role="group" aria-label="回顾内容"><button aria-pressed={view==='overview'} onClick={()=>setView('overview')}>饮食小结</button><button aria-pressed={view==='journal'} onClick={()=>setView('journal')}>用餐记录</button></div>
    {view==='journal'?<MealJournal userId={userId} initiallyOpen={initialRecording} onChanged={()=>setAttempt(value=>value+1)}/>:<>
      <div className="period-tabs" role="group" aria-label="回顾时间范围">{['day','week','month'].map(item=><button key={item} aria-pressed={period===item} className={period===item?'nav-active':''} onClick={()=>setPeriod(item)}>{item==='day'?'今天':item==='week'?'本周':'本月'}</button>)}</div>
      {loading&&<p className="busy-note" role="status">正在读取这段时间的记录…</p>}
      {consentRequired&&<div className="empty-state"><h2>要看看这段时间吃了什么吗？</h2><p>开启回顾后，可以对照计划、实际用餐和反馈。</p><button onClick={onEditConsent}>设置历史回顾</button><button onClick={()=>setView('journal')}>查看用餐记录</button></div>}
      {error&&<div className="error-state"><p className="error" role="alert">{error}</p><button onClick={()=>setAttempt(value=>value+1)}>重新读取回顾</button></div>}
      {data&&<>
        {data.period&&<p className="result-summary">{data.period.start} — {data.period.end}</p>}
        {empty&&<div className="empty-state"><h2>这段时间还没有记录</h2><button onClick={()=>setView('journal')}>记录已吃的一餐</button></div>}
        {!empty && <><section className="review-narrative" aria-label="这段时间"><div className="narrative-heading"><p className="eyebrow">这段时间</p><button className={`copy-review ${copied?'is-copied':''}`} onClick={()=>void copyReview()} aria-label="复制这段回顾">{copied?'✓ 已复制':'复制小结'}</button></div><p>{narrative(data)}</p></section>
        {data.insights?.length>0&&<section className="review-insights" aria-label="近期发现"><div className="insights-heading"><div><h2>近期变化</h2></div><span>基于本段记录</span></div><div className="insight-grid">{data.insights.map((item:any)=>{const retry=item.kind==='barrier'||item.kind==='preference';return <article className={`insight-card insight-${item.tone}`} key={item.kind}><p className="eyebrow">{item.evidence}</p><h3>{item.title}</h3><p>{item.body}</p><button className="insight-action" onClick={()=>retry?onStartAction?.():setView('journal')}>{retry?'再选一餐':'查看用餐记录'}<span aria-hidden="true">↗</span></button></article>})}</div></section>}
        {data.timeline?.length>0&&<section className="review-timeline" aria-label="计划与实际时间线"><div className="timeline-heading"><div><h2>计划与实际对照</h2></div><button className="timeline-record" onClick={()=>setView('journal')}>补记一餐</button></div><div className="timeline-list">{data.timeline.map((item:any)=><article className={`timeline-item timeline-${item.status}`} key={`${item.date}-${item.slot}`}><div className="timeline-marker" aria-hidden="true"/><div className="timeline-date"><strong>{item.date.slice(5).replace('-', ' / ')}</strong><span>{slotLabel(item.slot)}</span></div><div className="timeline-content">{item.planned.length>0&&<div><span className="timeline-label">计划</span><span>{item.planned.map((entry:any)=>entry.name).join('、')}</span></div>}{item.recorded.length>0&&<div><span className="timeline-label timeline-label-recorded">实际</span><span>{item.recorded.map((entry:any)=>`${entry.name}${entry.quantity==null?' · 份量未知':` · ${entry.quantity}${entry.unit||''}`}`).join('、')}</span></div>}{item.status==='unplanned'&&<small>计划外用餐</small>}{item.status==='same_slot'&&<small>同餐次，待核对关联</small>}{item.status==='planned'&&<><small>尚未记录实际用餐</small><button className="timeline-inline-action" onClick={()=>recordPlanned(item.planned[0],item)}>按计划记下这餐 <span aria-hidden="true">↗</span></button></>}</div><span className="timeline-status">{item.status==='matched'?'已关联':item.status==='same_slot'?'待核对':item.status==='unplanned'?'计划外':'待记录'}</span></article>)}</div></section>}
        <div className="review-grid">
          <Metric title="计划餐次" value={data.plan?.planned_meals??0} caption="计划内"/>
          <Metric title="实际记录" value={data.actual?.recorded_meals??0} caption="已记录的用餐"/>
          <Metric title="完成的建议" value={data.north_star?.value??0} caption="按用餐日期统计"/>
          <Metric title="已反馈的行动" value={ratio(data.actions?.feedback_coverage, pendingFeedbackWindow)} caption={data.actions?.feedback_coverage?.denominator?`${data.actions.feedback_coverage.numerator} / ${data.actions.feedback_coverage.denominator} 项已选行动`:pendingFeedbackWindow?'满 24 小时后汇总':'有反馈后再统计'}/>
          <Metric title="反馈中已完成" value={ratio(data.actions?.completion_among_feedback, pendingFeedbackWindow)} caption={data.actions?.completion_among_feedback?.denominator?`${data.actions.completion_among_feedback.numerator} / ${data.actions.completion_among_feedback.denominator} 次明确反馈`:pendingFeedbackWindow?'窗口结束后统计比例':'未反馈不算失败'}/>
          {!!data.unknowns?.length && <details className="review-panel"><summary>缺少的记录</summary>
            {data.unknowns.map((item:any)=><p key={item.kind}>{item.message}</p>)}
          </details>}
        </div>
        </>}
      </>}
    </>}
  </section></div>
}
