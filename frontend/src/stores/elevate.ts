import { defineStore } from 'pinia'
import { isApiError } from '../api/client'
import router from '../router'
import { errorText } from '../utils/feedback'
import { useSessionStore } from './session'

interface ElevateState {
  visible: boolean
  submitting: boolean
  error: string
}

// 全局唯一：任意数量的并发请求共享同一个 TOTP 模态与同一次验证结果。
let pendingPromise: Promise<boolean> | null = null
let pendingResolve: ((ok: boolean) => void) | null = null

export const useElevateStore = defineStore('elevate', {
  state: (): ElevateState => ({
    visible: false,
    submitting: false,
    error: '',
  }),

  actions: {
    /** 弹出（或复用）二次验证模态；验证成功返回 true，取消返回 false。 */
    request(): Promise<boolean> {
      if (!pendingPromise) {
        this.visible = true
        this.submitting = false
        this.error = ''
        pendingPromise = new Promise<boolean>((resolve) => {
          pendingResolve = resolve
        })
      } else {
        this.visible = true
      }
      return pendingPromise
    },

    finish(ok: boolean): void {
      const resolve = pendingResolve
      pendingResolve = null
      pendingPromise = null
      this.visible = false
      this.submitting = false
      this.error = ''
      resolve?.(ok)
    },

    cancel(): void {
      if (this.submitting) return
      this.finish(false)
    },

    async submit(totp: string): Promise<boolean> {
      if (this.submitting) return false
      const code = totp.trim()
      if (!/^\d{6}$/.test(code)) {
        this.error = '请输入 6 位 TOTP 验证码'
        return false
      }
      this.submitting = true
      this.error = ''
      const session = useSessionStore()
      try {
        await session.elevate(code)
        this.finish(true)
        return true
      } catch (error) {
        if (isApiError(error) && error.code === 'UNAUTHENTICATED') {
          this.finish(false)
          session.applyUnauthenticated()
          const current = router.currentRoute.value
          void router.replace({
            name: 'login',
            query: current.fullPath && current.fullPath !== '/' ? { redirect: current.fullPath } : {},
          })
          return false
        }
        this.error = errorText(error)
        this.submitting = false
        return false
      }
    },
  },
})
