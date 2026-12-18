import { useEffect, useRef, useState } from 'react'
import { api } from '../lib/api'
import { useSessionDraft } from '../lib/useSessionDraft'

type FoodRecord={name:string;source:string;source_id?:string|null;source_url?:string|null;retrieved_at?:string;data_version?:string|null;nutrients?:Record<string,number|null>;ingredients_known?:boolean;allergens_known?:boolean;ingredients?:string[];allergens?:string[]}
type Assessment={record:FoodRecord;status:string;reasons?:string[];unknown_fields?:string[]}
type Result={assessments?:Assessment[];failures?:Record<string,string>;conflicts?:unknown[];personalized?:boolean}
type VisionResult={personalized?:boolean;model?:string;image_kind?:string;brand?:string|null;notes?:string;suggested_query?:string;assessment:Assessment;usage?:{input_tokens?:number|null;output_tokens?:number|null}}

const sources:Record<string,string>={
  open_food_facts:'Open Food Facts 包装食品库',
  china_cdc_food_composition:'中国疾控中心食物成分表',
  usda_fooddata_central:'USDA 基础食品营养库',
  vision_image_extract:'图片识别提取',
}
const imageKindLabels:Record<string,string>={
  packaged_label:'包装 / 营养标签',
  dish_photo:'菜品实拍',
  menu:'菜单图片',
  unknown:'图片内容',
}
const fieldLabels:Record<string,string>={ingredients:'配料',allergens:'过敏原',allergies:'过敏信息',price:'价格',nutrients:'营养数据'}

function safeLink(value?:string|null) {
  try{const url=new URL(value??'');return ['https:','http:'].includes(url.protocol)?url.href:null}catch{return null}
}

function cleanIngredientQuery(value: string) {
  return value.replace(/[（(][^）)]*[）)]/g, '').trim() || value.trim()
}

async function prepareImageDataUrl(file: File): Promise<string> {
  const allowed = ['image/jpeg', 'image/png', 'image/webp']
  if (file.type && !allowed.includes(file.type)) {
    throw new Error('仅支持 JPG、PNG 或 WebP 格式的图片。')
  }
  const rawDataUrl = await new Promise<string>((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => typeof reader.result === 'string' ? resolve(reader.result) : reject(new Error('图片读取失败'))
    reader.onerror = () => reject(new Error('图片读取失败'))
    reader.readAsDataURL(file)
  })
  try {
    const img = await new Promise<HTMLImageElement>((resolve, reject) => {
      const el = new Image()
      el.onload = () => resolve(el)
      el.onerror = () => reject(new Error('图片解码失败'))
      el.src = rawDataUrl
    })
    const maxEdge = 1280
    const scale = Math.min(1, maxEdge / Math.max(img.width || 1, img.height || 1))
    if (scale === 1 && file.size <= 1_200_000 && allowed.includes(file.type)) {
      return rawDataUrl
    }
    const canvas = document.createElement('canvas')
    canvas.width = Math.max(1, Math.round(img.width * scale))
    canvas.height = Math.max(1, Math.round(img.height * scale))
    const ctx = canvas.getContext('2d')
    if (!ctx) return rawDataUrl
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height)
    return canvas.toDataURL('image/jpeg', 0.86)
  } catch {
    throw new Error('图片无法解码，请换一张 JPG、PNG 或 WebP 图片。')
  }
}

function Nutrients({record}:{record:FoodRecord}) {
  const values=record.nutrients??{}
  const known=(suffix:string)=>Object.entries(values).some(([key,value])=>key.endsWith(suffix)&&typeof value==='number'&&Number.isFinite(value))
  const basis=!known('_100g')&&known('_100ml')?'100ml':'100g'
  const metrics=[
    {name:'热量',unit:'kcal',keys:[`energy-kcal_${basis}`,`energy_kcal_${basis}`]},
    {name:'蛋白质',unit:'g',keys:[`proteins_${basis}`,`protein_g_${basis}`]},
    {name:'脂肪',unit:'g',keys:[`fat_${basis}`,`fat_g_${basis}`]},
    {name:'碳水',unit:'g',keys:[`carbohydrates_${basis}`,`carbohydrates_g_${basis}`]},
  ]
  if(!known('_100g')&&!known('_100ml')) return null
  return <div className="food-nutrition-block">
    <p className="nutrient-basis">每 {basis==='100ml'?'100 毫升':'100 克'}参考营养</p>
    <dl className="food-nutrients">
      {metrics.map(metric=>{
        const key=metric.keys.find(k=>typeof values[k]==='number'&&Number.isFinite(values[k]))
        return <div key={metric.name}><dt>{metric.name}</dt><dd>{key?`${values[key]} ${metric.unit}`:'未知'}</dd></div>
      })}
    </dl>
  </div>
}

function FoodCard({item,onEditProfile,onLogFood,personalized}:{item:Assessment;onEditProfile:()=>void;onLogFood?:(name:string)=>void;personalized:boolean}) {
  const {record}=item,link=safeLink(record.source_url)
  const timestamp=record.retrieved_at?new Date(record.retrieved_at):null
  const isVision=record.source==='vision_image_extract'
  const statusText = !personalized ? '参考资料' : item.status==='safe' ? '未见冲突' : item.status==='blocked' ? '过敏/忌口冲突' : '需核对'
  const summaryNote = personalized
    ? item.status==='blocked'
      ? '包含你设置的过敏原或忌口食材，建议避开。'
      : isVision
        ? '图片识别仅供参考，请以实物或包装配料表为准。'
        : item.unknown_fields?.length
          ? `缺少${item.unknown_fields.map(field=>fieldLabels[field]??field).join('、')}信息，请结合包装核对。`
          : '资料中没看到你标记的过敏原或忌口食材。'
    : isVision
      ? '请对照包装上的过敏原标注。'
      : '还没有过敏信息，暂时只能查看食品资料。'

  return <article className="food-card">
    <div className="food-card-head">
      <h2>{record.name}</h2>
      <span className={`food-status food-${item.status}`}>{statusText}</span>
    </div>
    <p className="food-interpretation">{summaryNote}</p>
    {((!personalized || item.reasons?.includes('hard_constraints_unknown')) || (onLogFood && item.status!=='blocked')) && <div className="button-row">
      {(!personalized || item.reasons?.includes('hard_constraints_unknown'))&&<button className="primary-action secondary" onClick={onEditProfile}>补充过敏和忌口</button>}
      {onLogFood && item.status!=='blocked' && <button type="button" className="quiet-button" onClick={()=>onLogFood(record.name)}>记下这餐 ↗</button>}
    </div>}

    <Nutrients record={record}/>

    {(!!record.allergens?.length || !!record.ingredients?.length) && <div className="food-facts-list">
      {!!record.allergens?.length && <p><strong>可能含过敏原：</strong>{record.allergens.join('、')}</p>}
      {!!record.ingredients?.length && <p><strong>可见配料：</strong>{record.ingredients.join('、')}</p>}
    </div>}

    <details className="food-provenance">
      <summary>查看数据来源与核对详情</summary>
      <div className="provenance-body">
        <p>数据来源：{sources[record.source]??record.source}</p>
        {record.source_id&&<p>来源编号：{record.source_id}</p>}
        {record.data_version&&<p>数据版本：{record.data_version}</p>}
        {timestamp&&!Number.isNaN(timestamp.getTime())&&<p>读取时间：<time dateTime={record.retrieved_at}>{timestamp.toLocaleString('zh-CN')}</time></p>}
        <p>配料完整度：{record.ingredients_known?'来源有提供':'未提供完整配料，需核对包装'}</p>
        <p>过敏原标注：{record.allergens_known?'来源有提供':'未标注，需核对包装'}</p>
        {link&&<a href={link} target="_blank" rel="noreferrer">查看原文</a>}
      </div>
    </details>
  </article>
}

export function FoodScreen({userId,profileVersion,onEditProfile,onLogFood}:{userId:string;profileVersion:number;onEditProfile:()=>void;onLogFood?:(name:string)=>void}) {
  const [query,setQuery]=useSessionDraft(`${userId}:food-query`,'')
  const [result,setResult]=useSessionDraft<{term:string;data:Result}|null>(`${userId}:food-result:${profileVersion}`,null)
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  const [searched,setSearched]=useState('')
  const generation=useRef(0)
  const composing=useRef(false)

  const [visionConfigured,setVisionConfigured]=useState<boolean|null>(null)
  const [visionModel,setVisionModel]=useState<string|null>(null)
  const [imageDataUrl,setImageDataUrl]=useState('')
  const [imageFileName,setImageFileName]=useState('')
  const [imageHint,setImageHint]=useState('')
  const [imageConsent,setImageConsent]=useState(false)
  const [visionBusy,setVisionBusy]=useState(false)
  const [visionError,setVisionError]=useState('')
  const [visionResult,setVisionResult]=useState<VisionResult|null>(null)
  const fileInputRef=useRef<HTMLInputElement>(null)
  const imageGeneration=useRef(0)

  useEffect(()=>{
    let active=true
    api.status().then(status=>{
      if(!active)return
      setVisionConfigured(Boolean(status.vision_configured))
      setVisionModel(status.vision_model??null)
    }).catch(()=>{})
    return ()=>{active=false;generation.current+=1;imageGeneration.current+=1}
  },[])

  async function search(value=query) {
    const term=value.trim()
    if(busy||!term)return
    setResult(null);setError('')
    if(term.length>120){setError('请输入 1 至 120 个字符的食物名称或品牌。');return}
    const current=++generation.current;setBusy(true);setSearched(term)
    try{const data=await api.foodSearch(userId,term);if(current===generation.current)setResult({term,data})}
    catch(e){if(current===generation.current)setError(e instanceof Error?e.message:'资料查询暂时不可用')}
    finally{if(current===generation.current)setBusy(false)}
  }

  async function handleFileSelect(file: File | null) {
    const current=++imageGeneration.current
    setVisionError(''); setVisionResult(null); setImageConsent(false)
    setImageDataUrl(''); setImageFileName('')
    if (!file) {
      setImageDataUrl(''); setImageFileName('')
      return
    }
    try {
      const prepared = await prepareImageDataUrl(file)
      if(current!==imageGeneration.current)return
      setImageDataUrl(prepared)
      setImageFileName(file.name)
    } catch (e) {
      if(current!==imageGeneration.current)return
      setImageDataUrl(''); setImageFileName('')
      setVisionError(e instanceof Error ? e.message : '无法读取该图片，请换一张 JPG/PNG/WebP 图片。')
    }
  }

  async function runVision() {
    if (visionBusy || !imageDataUrl) return
    if (!imageConsent) {
      setVisionError('请先勾选同意发送图片识别。')
      return
    }
    setVisionBusy(true); setVisionError(''); setVisionResult(null)
    try {
      const parsed = await api.foodParseImage({
        user_id: userId,
        image_data_url: imageDataUrl,
        hint: imageHint.trim(),
        consent_confirmed: true,
      }) as VisionResult
      setVisionResult(parsed)
    } catch (e) {
      setVisionError(e instanceof Error ? e.message : '图片识别暂时不可用，请改用上方文字搜索。')
    } finally {
      setVisionBusy(false)
    }
  }

  function clearImage() {
    imageGeneration.current+=1
    setImageDataUrl(''); setImageFileName(''); setImageHint(''); setImageConsent(false); setVisionError(''); setVisionResult(null)
    if (fileInputRef.current) fileInputRef.current.value = ''
  }

  const data=result?.data,hasFailures=Boolean(data?.failures&&Object.keys(data.failures).length)
  return <div className="workspace food-workspace"><section className="workspace-main">
    <h1>食品核对</h1>
    <p className="lede">查营养成分和过敏原。</p>

    <form className="search-form" onSubmit={e=>{e.preventDefault();if(!composing.current)void search()}}>
      <input aria-label="搜索食品" maxLength={120} value={query} onCompositionStart={()=>{composing.current=true}} onCompositionEnd={()=>{composing.current=false}} onChange={e=>setQuery(e.target.value)} placeholder="输入食物名称，比如燕麦"/>
      <button type="submit" disabled={busy||!query.trim()}>{busy?'查询中…':'查询'}</button>
    </form>

    {visionConfigured !== null && <section className="vision-upload-card" aria-label="上传图片识别食品">
      <div className="vision-upload-head">
        <h2>拍照识别</h2>
        <span className={`vision-badge ${visionConfigured ? 'ready' : 'pending'}`} title={visionModel ? `当前视觉模型：${visionModel}` : undefined}>
          {visionConfigured ? '识图已就绪' : '未配置识图密钥'}
        </span>
      </div>
      {visionConfigured ? <>
      <p className="field-help">支持食品包装、营养表或菜品照片，不保存原图。</p>
      <div className="vision-file-row">
        <label className="vision-file-picker">
          <input ref={fileInputRef} type="file" accept="image/jpeg,image/png,image/webp" disabled={visionBusy} onChange={e=>void handleFileSelect(e.target.files?.[0]??null)} />
          <span>{imageFileName ? `已选：${imageFileName}` : '选择图片'}</span>
        </label>
        {imageDataUrl && <button type="button" className="quiet-button" disabled={visionBusy} onClick={clearImage}>重选</button>}
      </div>
      {imageDataUrl && <div className="vision-preview-row">
        <img className="vision-preview" src={imageDataUrl} alt="待识别食品图片预览" />
        <div className="vision-controls">
          <label>补充一句（可选）
            <input value={imageHint} maxLength={160} onChange={e=>setImageHint(e.target.value)} placeholder="例如：零食配料表、外卖午餐" />
          </label>
          <label className="vision-consent">
            <input type="checkbox" checked={imageConsent} onChange={e=>setImageConsent(e.target.checked)} />
            <span>同意发送此图用于识图（不留存原图，结果需人工核对）</span>
          </label>
          <div className="button-row">
            <button type="button" disabled={visionBusy||!imageConsent} onClick={()=>void runVision()}>{visionBusy?'正在识图…':'开始识图'}</button>
          </div>
        </div>
      </div>}
      {visionBusy && <p className="busy-note" role="status"><span className="spinner"/>正在识别图片，一般需要 5–20 秒…</p>}
      {visionError && <div className="error-state"><p className="error" role="alert">{visionError}</p></div>}
      {visionResult && <div className="vision-result-box">
        <div className="vision-result-meta">
          <span>类型：{imageKindLabels[visionResult.image_kind ?? 'unknown'] ?? '图片内容'}</span>
          {visionResult.brand && <span>品牌：{visionResult.brand}</span>}
        </div>
        {visionResult.notes && <p className="notice">{visionResult.notes}</p>}
        <FoodCard item={visionResult.assessment} personalized={Boolean(visionResult.personalized)} onEditProfile={onEditProfile} onLogFood={onLogFood} />
        {!!visionResult.assessment.record.ingredients?.length && <div className="vision-ingredient-chips">
          <span className="vision-chips-label">点击食材查看每 100g 参考营养：</span>
          <div className="button-row">
            {visionResult.assessment.record.ingredients.slice(0, 12).map(item => {
              const term = cleanIngredientQuery(item)
              return <button key={item} type="button" className="quiet-button" disabled={busy} onClick={() => { setQuery(term); void search(term) }}>{item}</button>
            })}
          </div>
        </div>}
      </div>}
      </> : <p className="field-help">图片识别暂未配置，可先使用上方的文字搜索。</p>}
    </section>}

    {busy&&<p className="busy-note" role="status"><span className="spinner"/>正在查询“{searched}”…</p>}
    {!result&&!busy&&!error&&!visionResult&&<div className="empty-state"><h2>常见食物</h2><div className="button-row">{['燕麦','鸡蛋','牛奶','鸡胸肉','米饭','西兰花','花生'].map(term=><button key={term} onClick={()=>{setQuery(term);void search(term)}}>{term}</button>)}</div></div>}
    {error&&<div className="error-state"><p className="error" role="alert">{error}</p><button onClick={()=>void search()} disabled={busy}>重试</button></div>}
    {data&&<div className="food-results"><p className="result-summary">“{result.term}” 找到 {data.assessments?.length??0} 条参考资料</p>
      {hasFailures&&<div className="notice" role="status">部分在线数据源暂不可用，以下显示已获取到的资料。</div>}
      {!!data.conflicts?.length&&<div className="notice">不同来源对同名食品的标注有差异，请以实物包装为准。</div>}
      {data.assessments?.length?data.assessments.map((item,index)=><FoodCard key={`${item.record.source}-${item.record.source_id}-${index}`} item={item} personalized={Boolean(data.personalized)} onEditProfile={onEditProfile} onLogFood={onLogFood}/>):<div className="notice">暂未查到匹配记录，可以换个常见名称试试。</div>}
    </div>}
  </section></div>
}
