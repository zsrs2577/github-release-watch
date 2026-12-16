import { defineStore } from 'pinia'
import { statusApi } from '../api/endpoints'

interface AppState {
  frontendVersion: string
  backendVersion: string
  backendVersionLoaded: boolean
}

export const useAppStore = defineStore('app', {
  state: (): AppState => ({
    frontendVersion: __APP_VERSION__,
    backendVersion: '',
    backendVersionLoaded: false,
  }),

  actions: {
    setBackendVersion(version: string | null | undefined): void {
      if (!version) return
      this.backendVersion = version
      this.backendVersionLoaded = true
    },

    /** 通过公开的 /healthz 获取后端版本（失败时静默忽略，不阻塞界面）。 */
    async loadHealthz(): Promise<void> {
      try {
        const response = await statusApi.healthz()
        this.setBackendVersion(response.version)
      } catch {
        this.backendVersionLoaded = true
      }
    },
  },
})
