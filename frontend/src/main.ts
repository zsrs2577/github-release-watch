import { createApp } from 'vue'
import App from './App.vue'
import router from './router'
import { configureApiClient } from './api/client'
import { pinia } from './stores'
import { useElevateStore } from './stores/elevate'
import { useSessionStore } from './stores/session'
import './styles/main.css'

const app = createApp(App)
app.use(pinia)

const session = useSessionStore(pinia)
const elevate = useElevateStore(pinia)

// API 客户端依赖注入：CSRF 来自会话 store（不持久化）；401 清理会话并回登录页；
// ELEVATE_REQUIRED 弹出全局唯一的 TOTP 模态并在成功后自动重试原请求。
configureApiClient({
  getCsrfToken: () => session.csrfToken,
  refreshSession: async () => {
    await session.fetchMe()
  },
  onUnauthorized: () => {
    session.applyUnauthenticated()
    const current = router.currentRoute.value
    if (current.meta.public) return
    void router.replace({
      name: 'login',
      query: current.fullPath && current.fullPath !== '/' ? { redirect: current.fullPath } : {},
    })
  },
  onElevateRequired: () => elevate.request(),
})

app.use(router)
app.mount('#app')
