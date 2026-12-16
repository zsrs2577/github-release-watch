import { onScopeDispose, ref, type Ref } from 'vue'

/** 定时刷新的当前时间戳（毫秒），用于计算二次验证有效期等相对状态。 */
export function useNow(intervalMs = 10_000): Ref<number> {
  const now = ref(Date.now())
  const timer = window.setInterval(() => {
    now.value = Date.now()
  }, intervalMs)
  onScopeDispose(() => {
    window.clearInterval(timer)
  })
  return now
}
