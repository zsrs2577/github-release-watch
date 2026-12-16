import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import router from './router'
import './styles/main.css'

const app = createApp(App)

// Pinia 目前只做初始化，store 留待阶段 0 实现（见 docs/PROJECT_INIT.md 第 12 节）。
app.use(createPinia())
app.use(router)

app.mount('#app')
