/// <reference types="vite/client" />
import 'vue-router'

declare global {
  /** 由 Vite define 注入的前端版本号（来自 frontend/package.json）。 */
  const __APP_VERSION__: string
}

declare module 'vue-router' {
  interface RouteMeta {
    /** 公开路由（无需登录守卫），如 /login、/oauth/github、404。 */
    public?: boolean
    title?: string
    /** 详情页高亮的侧边导航路径。 */
    activeMenu?: string
  }
}
