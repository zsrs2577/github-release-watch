import type { RouteLocationRaw, Router } from 'vue-router'

const NON_RETURN_PATHS = new Set(['/login', '/oauth/github'])

/** 当前历史记录中可返回的站内路径；直接打开详情页或来源是登录页时返回 null。 */
export function previousInAppPath(): string | null {
  if (typeof window === 'undefined') return null
  const state = window.history.state as { back?: unknown } | null
  const back = state && typeof state.back === 'string' ? state.back : null
  if (!back || !back.startsWith('/') || back.startsWith('//')) return null
  const path = back.split(/[?#]/, 1)[0] ?? ''
  if (NON_RETURN_PATHS.has(path)) return null
  const current = `${window.location.pathname}${window.location.search}${window.location.hash}`
  if (back === current) return null
  return back
}

/** 优先原路返回，没有可用的站内来源时才跳到 fallback。 */
export function goBackOr(router: Router, fallback: RouteLocationRaw): void {
  if (previousInAppPath()) {
    router.back()
    return
  }
  void router.push(fallback)
}
