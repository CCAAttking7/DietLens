export type TaskState = 'created' | 'context' | 'candidates' | 'awaiting_confirmation' | 'adopted' | 'feedback' | 'review' | 'done' | 'stopped' | 'cancelled'
export type FeedbackEntry = { reason?:string; execution: 'complete'|'partial'|'not_done'|'unknown'; performed_at?: string | null; note: string; recorded_at?: string; version?: number }
export type Candidate = { action_id: string; behavior: string; cue: string; effort: string; rationale: string; dimension?: string; execution?: FeedbackEntry['execution'] | null; feedback_history?: FeedbackEntry[] }
export type ProfileDraft = { task_id: string; user_id: string; expected_version: number; proposed: Record<string, unknown>; changes: Record<string, unknown> }
export type Profile = {
  user_id: string
  version?: number
  goal?: string | null
  budget?: number | null
  allergies?: string[]
  hard_avoids?: string[]
  dislikes?: string[]
  cuisine_preferences?: string[]
  flavor_preferences?: string[]
  dining_habits?: string[]
  eating_pace?: string | null
  snack_trigger?: string | null
  guidance_style?: string | null
  confirmed_fields?: string[]
  consents?: Record<string, boolean>
}
export type MealChoice = {task_id:string; version:number; meal:string; name:string; date:string; at:string}
export type CompanionTurn = {
  kind:'offer'|'clarify'|'allergies'|'record'|'listen'|'feedback'|'plan'|'review'|'decided'
  choice?:MealChoice
  mode:string; reply:string; source:string; trace:string[]
  draft?:Record<string,unknown>; task?:Task; choices?:string[]
  food?:string; meal?:string; reason?:string; yesterday?:boolean; note?:string
}
export type Opportunity = {kind:string; id?:string; task_id?:string; text?:string; trace:string[]; option?:string; version?:number}
export type MealPriority = 'convenience' | 'taste' | 'undecided'
export type Task = { task_id: string; task_type?: 'micro_action'|'quick_log'|'plan'|'explore'|'reflect'|string; state: TaskState; care_state?: string; version: number; context?: Record<string, unknown>; pending_record?: Record<string, unknown> | null; candidates?: Candidate[]; selected_action_id?: string; stopped_reason?: string | null; linked_objects?: Record<string, unknown>; meal_choice?: MealChoice | null; updated_at?: string }
export type TaskEvent = { event_type: string; task_id: string; user_id: string; payload?: Record<string, unknown>; timestamp: string }
export type MealRecord = { record_id: string; user_id: string; meal_date: string; meal_slot: string; name: string; quantity: number | null; unit: string | null; source: string; status: string; version: number; plan_id?: string | null; plan_item_id?: string | null }
export type Plan = { plan_id: string; user_id: string; start_date: string; days: number; servings: number; version: number; status: string; alternative:boolean; items: Array<Record<string, any>> }
export type ShoppingList = { list_id: string; status: string; items: Array<Record<string, any>> }
export type ShoppingItem = {item_id:string;ingredient_id:string;name:string;quantity:number;unit:string;needed:number|null;gap_status:string;purchase_status:string;preparation_status:string;adjustment:number;source_plan_item_ids:string[]}

const base = (import.meta.env.VITE_DIETLENS_API_URL as string | undefined) ?? ''
let accessToken: string | null = null
export function setAccessToken(token: string | null) { accessToken = token }
export class ApiError extends Error {
  constructor(public readonly code: string, message: string) { super(message) }
}
async function request<T>(path: string, init?: RequestInit, timeoutMs = 20000): Promise<T> {
  const headers: Record<string, string> = {'Content-Type': 'application/json'}
  if (accessToken) headers.Authorization = `Bearer ${accessToken}`
  let response: Response
  try {
    response = await fetch(`${base}${path}`, {...init, headers: {...headers, ...(init?.headers ?? {})}, signal: AbortSignal.timeout(timeoutMs)})
  } catch {
    throw new Error('连接中断了，请稍后重试。')
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null) as {detail?: {code?: string}} | null
    const code = body?.detail?.code
    const messages: Record<string,string> = {
      invalid_profile_preferences: '有个选项已经更新，请重新选择。',
      conversation_unavailable: '这次没收到回复。刚才的话还在，可以再发一次。',
      meal_choice_closed: '这顿已经收起了。可以在用餐记录里补记。',
      operation_conflict: '这顿已处理过，请查看用餐记录。',
      invalid_profile_terms: '请检查填写的食物名称。',
      authentication_required: '登录状态已失效，请重新登录。',
      version_conflict: '这份内容已更新，请重新读取后再确认。',
      invalid_inventory_item: '请检查数量和单位，支持 g、kg、ml、l、个、份、包等单位。',
      overlapping_plan_range: '这段日期与已有的多日计划重叠，请选择其他日期，或使用相同日期范围修改整份计划。',
      plan_not_confirmed: '这份计划已更新，请重新打开已保存的计划。',
      inventory_duplicate: '已有相同食材和单位的记录，请调整已有记录。',
      plan_replacement_incomplete: '请为每个冲突餐次选择保留当前安排或替换为新安排。',
      plan_replacement_required: '这份计划与当前餐次安排有冲突，请逐餐选择保留或替换。',
      invalid_food_query: '请输入 1 至 120 个字符的食物名称或品牌。',
      quick_log_draft_changed: '这条记录已经被修改，请重新预览后再保存。',
      model_budget_exhausted: '这条餐次的自动整理次数已用完。你可以手动填写餐次和选项，或开始一条新记录。',
      task_stopped: '这条餐次已经停下，请从页面上的操作继续。',
      task_not_collecting_context: '这条餐次已进入下一步，请刷新状态后继续。',
      allergies_unconfirmed: '有对哪些食物过敏吗？',
      profile_changed: '饮食档案已经更新，请重新核对这条餐次后再选择。',
      task_not_awaiting_confirmation: '这条餐次的状态已经变化，请重新读取后再操作。',
      task_not_awaiting_feedback: '这条行动暂时不能提交反馈，请重新读取后再试。',
      task_not_feedback_correctable: '这条反馈目前不能修改，请重新读取当前记录。',
      image_consent_required: '请先勾选允许外传图片，再开始识图。',
      vision_not_configured: '后端尚未配置视觉模型 API Key。请在项目根目录 .env 中填入 DIETLENS_VISION_API_KEY 并重启后端。',
      invalid_image_data: '图片格式不受支持，请上传 JPG、PNG 或 WebP 图片。',
      image_too_large: '图片体积过大，请换一张不超过 6 MB 的图片。',
      model_authentication_failed: '视觉模型 API Key 无效或未生效，请检查 .env 中的 DIETLENS_VISION_API_KEY。',
      model_access_denied: '当前 API Key 无权调用该视觉模型或免费额度已用完，请检查阿里云百炼控制台配置。',
      model_rate_limited: '视觉模型请求过于频繁，请稍等几秒再试。',
      model_timeout: '图片识别超时，请稍后重试或改用上方文字搜索。',
      model_connection_failed: '暂时无法连接视觉模型服务，请检查网络或接口地址后重试。',
      invalid_model_response: '视觉模型返回结果无法整理，请重试或改用上方文字搜索。',
    }
    throw new ApiError(code ?? `http_${response.status}`, code ? (messages[code] ?? code) : response.status >= 500 ? '服务暂时不可用，请稍后重试，填写的内容已保留。' : `请求未完成（${response.status}），请检查输入后重试。`)
  }
  return response.json() as Promise<T>
}
export const api = {
  pendingMeals: (userId:string) => request<MealChoice[]>('/api/companion/choices?user_id='+encodeURIComponent(userId)),
  resolveMeal: (item:MealChoice, record?:{meal_date:string;meal:string;name:string}) =>
    request<Task>('/api/companion/choices/'+encodeURIComponent(item.task_id),{method:'POST',
      body:JSON.stringify({expected_version:item.version,outcome:record?'record':'dismiss',...record})}),
  turn: (user_id:string, content:string, draft:Record<string,unknown>|undefined, history:Array<{role:string;text:string}>, command:boolean) =>
    request<CompanionTurn>('/api/companion/turn',{method:'POST',body:JSON.stringify({user_id,content,draft,history,command})}),
  opportunity: (userId:string) => request<Opportunity>('/api/companion/opportunity?user_id='+encodeURIComponent(userId)),
  acknowledge: (user_id:string,id:string,outcome:string) => request<Opportunity>('/api/companion/opportunity',{method:'POST',body:JSON.stringify({user_id,id,outcome})}),
  status: () => request<{auth_mode:'demo'|'supabase'; vision_configured?:boolean; vision_model?:string|null}>('/api/status'),
  profilePreview: (body: {user_id:string; changes:Record<string,unknown>; expected_version:number; consents:Record<string,boolean>}) => request<ProfileDraft>('/api/profile/preview',{method:'POST',body:JSON.stringify(body)}),
  profileConfirm: (body: {user_id:string; task_id:string; operation_key:string; expected_version:number}) => request<Profile>('/api/profile/confirm',{method:'POST',body:JSON.stringify(body)}),
  recentTasks: (userId:string) => request<Task[]>(`/api/tasks?user_id=${encodeURIComponent(userId)}`),
  createTask: (body: {user_id: string; task_type?: 'micro_action'|'quick_log'|'plan'|'explore'|'reflect'}) => request<Task>('/api/tasks',{method:'POST',body:JSON.stringify(body)}),
  sendMessage: (taskId:string, content:string) => request<{intent:Record<string,unknown>;task:Task;model_status:'validated'|'manual_fallback'|'unknown'}>(`/api/tasks/${taskId}/messages`,{method:'POST',body:JSON.stringify({content})}),
  confirmContext: (task:Task, meal:string, options:string[], priority?:MealPriority, budget?:number, flavor?:string, coaching = false) => request<Task>(`/api/tasks/${task.task_id}/context`,{method:'POST',body:JSON.stringify({meal,options,priority,budget,flavor,coaching,expected_version:task.version})}),
  confirm: (taskId:string, actionIndex:number, expected_version?:number) => request<Task>(`/api/tasks/${taskId}/confirm`,{method:'POST',body:JSON.stringify({action_index:actionIndex,expected_version})}),
  feedback: (taskId:string, execution:string, note='', performedAt?:string,reason?:string) => request<Task>(`/api/tasks/${taskId}/feedback`,{method:'POST',body:JSON.stringify({execution,note,reason,performed_at:performedAt})}),
  correctFeedback: (taskId:string, execution:string, note='', performedAt?:string, operationKey?:string, expectedVersion?:number,reason?:string) => request<Task>(`/api/tasks/${taskId}/feedback/correct`,{method:'POST',body:JSON.stringify({execution,note,reason,performed_at:performedAt,operation_key:operationKey,expected_version:expectedVersion})}),
  reminderStatus: (taskId:string) => request<{eligible:boolean;due:boolean;next_at:string|null;reminder_count:number}>(`/api/tasks/${taskId}/reminder`),
  remind: (taskId:string, operationKey?:string) => request<Task>(`/api/tasks/${taskId}/reminder${operationKey?`?operation_key=${encodeURIComponent(operationKey)}`:''}`,{method:'POST'}),
  review: (taskId:string) => request<Record<string,unknown>>(`/api/tasks/${taskId}/review`),
  workbenchReview: (userId:string, period='week') => request<Record<string,any>>(`/api/reviews?user_id=${encodeURIComponent(userId)}&period=${period}`),
  mealPreview: (body: Record<string,unknown>) => request<MealRecord>('/api/meal-records/preview',{method:'POST',body:JSON.stringify(body)}),
  quickLogPreview: (body: Record<string,unknown>) => request<{task:Task;record:MealRecord}>('/api/quick-log/preview',{method:'POST',body:JSON.stringify(body)}),
  quickLogConfirm: (taskId:string, body:MealRecord, operationKey?:string) => request<{task:Task;record:MealRecord}>(`/api/quick-log/confirm${operationKey?`?operation_key=${encodeURIComponent(operationKey)}`:''}`,{method:'POST',body:JSON.stringify({...body,task_id:taskId})}),
  mealConfirm: (body: MealRecord) => request<MealRecord>('/api/meal-records/confirm',{method:'POST',body:JSON.stringify(body)}),
  mealRecords: (userId:string) => request<MealRecord[]>(`/api/meal-records?user_id=${encodeURIComponent(userId)}&limit=20`),
  mealUpdate: (record:MealRecord, changes:Record<string,unknown>) => request<MealRecord>(`/api/meal-records/${encodeURIComponent(record.record_id)}`,{method:'PATCH',body:JSON.stringify({expected_version:record.version,changes})}),
  mealDelete: (record:MealRecord) => request<MealRecord>(`/api/meal-records/${encodeURIComponent(record.record_id)}?expected_version=${record.version}`,{method:'DELETE'}),
  planPreview: (body: Record<string,unknown>) => request<Plan>('/api/plans/preview',{method:'POST',body:JSON.stringify(body)}),
  plans: (userId:string) => request<Plan[]>(`/api/plans?user_id=${encodeURIComponent(userId)}&limit=30`),
  plan: (planId:string) => request<Plan>(`/api/plans/${encodeURIComponent(planId)}`),
  planConflicts: (planId:string) => request<Array<{item_id:string;meal_date:string;meal_slot:string;current_name:string}>>(`/api/plans/${encodeURIComponent(planId)}/conflicts`),
  planActiveSlots: (planId:string) => request<Array<Record<string,any>>>(`/api/plans/${encodeURIComponent(planId)}/active-slots`),
  planConfirm: (planId:string, slotDecisions?:Record<string,'replace'|'keep'>) => request<Plan>(`/api/plans/${encodeURIComponent(planId)}/confirm`,{method:'POST',body:JSON.stringify({slot_decisions:slotDecisions})}),
  planActivate: (planId:string, slotDecisions?:Record<string,'replace'|'keep'>) => request<Plan>(`/api/plans/${encodeURIComponent(planId)}/activate`,{method:'POST',body:JSON.stringify({slot_decisions:slotDecisions})}),
  planCancel: (planId:string) => request<Plan>(`/api/plans/${planId}/cancel`,{method:'POST'}),
  shoppingList: (planId:string) => request<ShoppingList>(`/api/plans/${planId}/shopping-list`,{method:'POST'}),
  shoppingDiff: (listId:string) => request<ShoppingItem[]>(`/api/shopping-lists/${encodeURIComponent(listId)}/inventory-diff`),
  inventory: (userId:string) => request<Array<Record<string,any>>>(`/api/inventory?user_id=${encodeURIComponent(userId)}`),
  inventoryUpsert: (body:Record<string,unknown>) => request<Record<string,any>>('/api/inventory',{method:'POST',body:JSON.stringify(body)}),
  activePlanSummary: (userId:string) => request<Array<Record<string,any>>>(`/api/inventory/active-plan-summary?user_id=${encodeURIComponent(userId)}`),
  shoppingItemUpdate: (listId:string,itemId:string,changes:Record<string,unknown>) => request<Record<string,any>>(`/api/shopping-lists/${encodeURIComponent(listId)}/items/${encodeURIComponent(itemId)}`,{method:'PATCH',body:JSON.stringify(changes)}),
  profile: (userId:string) => request<Profile>(`/api/profile/${encodeURIComponent(userId)}`),
  task: (taskId:string) => request<Task>(`/api/tasks/${encodeURIComponent(taskId)}`),
  taskEvents: (taskId:string) => request<TaskEvent[]>(`/api/tasks/${encodeURIComponent(taskId)}/events`),
  foodSearch: (userId:string, query:string) => request<Record<string,any>>(`/api/foods/search?user_id=${encodeURIComponent(userId)}&q=${encodeURIComponent(query)}`),
  foodParseImage: (body: {user_id:string; image_data_url:string; hint?:string; consent_confirmed:boolean}) => request<Record<string,any>>('/api/foods/parse-image',{method:'POST',body:JSON.stringify(body)}, 60000),
  exportData: (userId:string) => request<Record<string,any>>('/api/export',{method:'POST',body:JSON.stringify({user_id:userId})}),
  deleteData: (userId:string) => request<Record<string,any>>('/api/delete',{method:'POST',body:JSON.stringify({user_id:userId, confirmed:true})}),
}
