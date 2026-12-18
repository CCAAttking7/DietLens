import { api, type Profile } from './api'

export const choices = {
  cuisine_preferences: {
    chinese: '中餐', home_style: '家常菜', western: '西餐', japanese: '日料', korean: '韩餐',
    southeast_asian: '东南亚菜', open_to_anything: '都可以',
  },
  regional: { chuan: '川菜', yue: '粤菜', lu: '鲁菜', su: '苏菜', zhe: '浙菜', min: '闽菜', xiang: '湘菜', hui: '徽菜' },
  flavor_preferences: { light: '清淡', savory: '咸香', sour: '酸爽', spicy: '香辣', sweet: '偏甜', open_to_anything: '都可以' },
  dining_habits: {
    takeout: '点外卖', cafeteria: '吃食堂', home_cooking: '自己做', eat_out: '下馆子',
    regular: '按时吃饭', irregular: '饭点不固定', late_night: '常吃夜宵',
  },
  goal: { '多吃蔬菜': '多吃蔬菜', '少喝甜饮': '少喝甜饮', '吃慢一点': '吃慢一点' },
  eating_pace: { rush: '几口就吃完了', steady: '喜欢慢慢吃', varies: '忙起来就吃得快' },
  snack_trigger: { hungry: '肚子饿了', sight: '看见好吃的', stress: '压力大时', rarely: '很少吃' },
  guidance_style: { one_recommendation: '替我挑一道', compare_options: '挑两道，我来选', ask_first: '按今天的口味挑' },
}
export const sections = {
  tastes: '菜系与口味', habits: '用餐习惯与目标', behavior: '吃饭和点菜习惯',
  restrictions: '过敏与忌口', consent: '记忆与提醒',
}
export type PreferenceSection = keyof typeof sections
export type PreferenceEditor = PreferenceSection | 'welcome'
export const steps: PreferenceSection[] = ['tastes','habits','behavior','restrictions']
export const labelOf = (key: string) => {
  for (const group of Object.values(choices)) {
    if (Object.hasOwn(group, key)) return (group as Record<string, string>)[key]
  }
  return key
}

export function summarize(profile: Profile | null, section: PreferenceSection) {
  if (section === 'consent') return [profile?.consents?.history!==false && '选餐记忆',profile?.consents?.reminders && '站内提醒',profile?.consents?.review_history && '历史回顾'].filter(Boolean).join(' · ') || '已关闭'
  if (!profile) return '未填写'
  const facts: Record<Exclude<PreferenceSection, "consent">, (string | null | undefined)[]> = {
    tastes: [...profile.cuisine_preferences ?? [], ...profile.flavor_preferences ?? []],
    habits: [...profile.dining_habits ?? [], profile.goal],
    behavior: [profile.eating_pace, profile.snack_trigger ? '零食：' + labelOf(profile.snack_trigger) : '', profile.guidance_style],
    restrictions: [
      profile.confirmed_fields?.includes('allergies')
        ? profile.allergies?.length ? '过敏：' + profile.allergies.join('、') : '没有已知过敏'
        : '过敏情况未填写',
      profile.hard_avoids?.length ? '不吃：' + profile.hard_avoids.join('、') : '',
      profile.dislikes?.length ? '不喜欢：' + profile.dislikes.join('、') : '',
    ],
  }
  return facts[section].filter((item): item is string => Boolean(item)).map(labelOf).join(' · ') || '未填写'
}

export async function savePreferences(userId: string, profile: Profile | null, changes: Partial<Profile>, consents: Record<string, boolean> = {}) {
  const draft = await api.profilePreview({user_id: userId, expected_version: profile?.version ?? 0, changes, consents})
  return api.profileConfirm({
    user_id: userId, task_id: draft.task_id, expected_version: draft.expected_version,
    operation_key: 'web-preferences:' + draft.task_id,
  })
}
