import { createRouter, createWebHistory } from 'vue-router'
import type { RouteRecordRaw } from 'vue-router'
import OverviewView from '../views/OverviewView.vue'

// 阶段 0 之前的占位路由：仅首页 + 404 回首页。
// 阶段 0 再按 docs/PROJECT_INIT.md 第 12.1 节补充登录与各业务页面。
const routes: RouteRecordRaw[] = [
  {
    path: '/',
    name: 'overview',
    component: OverviewView,
  },
  {
    path: '/:pathMatch(.*)*',
    redirect: '/',
  },
]

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes,
})

export default router
