import { defineStore } from 'pinia'
import { isApiError } from '../api/client'
import { authApi } from '../api/endpoints'
import type { PasswordSource, SessionInfo } from '../api/types'

export function isElevatedUntil(until: string | null | undefined, now: number = Date.now()): boolean {
  if (!until) return false
  const timestamp = Date.parse(until)
  return !Number.isNaN(timestamp) && timestamp > now
}

interface SessionState {
  loaded: boolean
  authenticated: boolean
  csrfToken: string
  elevatedUntil: string | null
  totpConfigured: boolean
  passwordSource: PasswordSource | null
}

export const useSessionStore = defineStore('session', {
  state: (): SessionState => ({
    loaded: false,
    authenticated: false,
    csrfToken: '',
    elevatedUntil: null,
    totpConfigured: false,
    passwordSource: null,
  }),

  getters: {
    isElevated: (state): boolean => isElevatedUntil(state.elevatedUntil),
  },

  actions: {
    applySession(info: SessionInfo): void {
      this.loaded = true
      this.authenticated = true
      this.csrfToken = info.csrf_token
      this.elevatedUntil = info.elevated_until
      this.totpConfigured = info.totp_configured
      this.passwordSource = info.password_source
    },

    applyUnauthenticated(): void {
      this.loaded = true
      this.authenticated = false
      this.csrfToken = ''
      this.elevatedUntil = null
      this.totpConfigured = false
      this.passwordSource = null
    },

    setElevatedUntil(until: string | null): void {
      this.elevatedUntil = until
    },

    /** 调用 GET /api/auth/me 同步会话状态（也用于刷新 CSRF token）。 */
    async fetchMe(): Promise<void> {
      try {
        const response = await authApi.me()
        if (response.authenticated) {
          this.applySession(response)
        } else {
          this.applyUnauthenticated()
        }
      } catch (error) {
        this.loaded = true
        if (isApiError(error) && error.status === 401) {
          this.applyUnauthenticated()
        }
        // 网络错误时保留当前状态：首次加载走登录页，已登录状态不会因一次网络抖动被清空。
      }
    },

    async login(password: string, totp: string): Promise<SessionInfo> {
      const info = await authApi.login(password, totp)
      this.applySession(info)
      return info
    },

    async logout(): Promise<void> {
      try {
        await authApi.logout()
      } catch (error) {
        if (!(isApiError(error) && error.status === 401)) throw error
      } finally {
        this.applyUnauthenticated()
      }
    },

    async elevate(totp: string): Promise<void> {
      const response = await authApi.elevate(totp)
      this.setElevatedUntil(response.elevated_until)
    },
  },
})
