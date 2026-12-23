import { createRouter, createWebHistory } from 'vue-router'
import type { RouteRecordRaw } from 'vue-router'
import AppLayout from '../components/AppLayout.vue'
import { useSessionStore } from '../stores/session'

const routes: RouteRecordRaw[] = [
  {
    path: '/login',
    name: 'login',
    component: () => import('../views/LoginView.vue'),
    meta: { public: true, title: '登录' },
  },
  {
    path: '/oauth/github',
    name: 'oauth-github',
    component: () => import('../views/OAuthGithubView.vue'),
    meta: { public: true, title: 'GitHub 授权结果' },
  },
  {
    path: '/',
    component: AppLayout,
    children: [
      {
        path: '',
        name: 'overview',
        component: () => import('../views/OverviewView.vue'),
        meta: { title: '总览' },
      },
      {
        path: 'repos',
        name: 'repos',
        component: () => import('../views/ReposView.vue'),
        meta: { title: '仓库' },
      },
      {
        path: 'repos/:id(\\d+)',
        name: 'repo-detail',
        component: () => import('../views/RepoDetailView.vue'),
        meta: { title: '仓库详情', activeMenu: '/repos' },
      },
      {
        path: 'review',
        name: 'review',
        component: () => import('../views/ReviewView.vue'),
        meta: { title: '待审队列' },
      },
      {
        path: 'versions/:id(\\d+)',
        name: 'version-detail',
        component: () => import('../views/VersionDetailView.vue'),
        meta: { title: '版本详情', activeMenu: '/review' },
      },
      {
        path: 'reports',
        name: 'reports',
        component: () => import('../views/ReportsView.vue'),
        meta: { title: '日报' },
      },
      {
        path: 'reports/:date(\\d{4}-\\d{2}-\\d{2})',
        name: 'report-detail',
        component: () => import('../views/ReportDetailView.vue'),
        meta: { title: '日报详情', activeMenu: '/reports' },
      },
      {
        path: 'search',
        name: 'search',
        component: () => import('../views/SearchView.vue'),
        meta: { title: '搜索' },
      },
      {
        path: 'runs',
        name: 'runs',
        component: () => import('../views/RunsView.vue'),
        meta: { title: '运行记录' },
      },
      {
        path: 'runs/records',
        name: 'run-records',
        component: () => import('../views/RunRecordsView.vue'),
        meta: { title: '全部记录', activeMenu: '/runs' },
      },
      {
        path: 'runs/jobs/:id(\\d+)',
        name: 'job-detail',
        component: () => import('../views/AuditJobDetailView.vue'),
        meta: { title: '任务详情', activeMenu: '/runs' },
      },
      {
        path: 'runs/:id(\\d+)',
        name: 'run-detail',
        component: () => import('../views/RunDetailView.vue'),
        meta: { title: '运行详情', activeMenu: '/runs' },
      },
      {
        path: 'settings',
        name: 'settings',
        component: () => import('../views/SettingsView.vue'),
        meta: { title: '设置' },
      },
      {
        path: 'settings/github-oauth-guide',
        name: 'github-oauth-guide',
        component: () => import('../views/GitHubOAuthGuideView.vue'),
        meta: { title: 'GitHub OAuth 配置教程', activeMenu: '/settings' },
      },
      {
        path: 'audit-log',
        name: 'audit-log',
        component: () => import('../views/AuditLogView.vue'),
        meta: { title: '审计日志' },
      },
    ],
  },
  {
    path: '/:pathMatch(.*)*',
    name: 'not-found',
    component: () => import('../views/NotFoundView.vue'),
    meta: { public: true, title: '页面不存在' },
  },
]

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes,
  scrollBehavior() {
    return { top: 0 }
  },
})

/** 只允许站内绝对路径作为登录后的跳转目标，避免开放重定向。 */
function safeRedirect(value: unknown): string | null {
  if (typeof value !== 'string') return null
  if (!value.startsWith('/') || value.startsWith('//')) return null
  if (value === '/login' || value.startsWith('/login?') || value === '/oauth/github' || value.startsWith('/oauth/github?')) {
    return null
  }
  return value
}

router.beforeEach(async (to) => {
  const session = useSessionStore()
  if (!session.loaded) {
    await session.fetchMe()
  }

  if (to.name === 'login') {
    if (session.authenticated) {
      return safeRedirect(to.query.redirect) ?? { name: 'overview' }
    }
    return true
  }

  const isPublic = to.matched.some((record) => record.meta.public === true)
  if (isPublic) return true

  if (!session.authenticated) {
    return {
      name: 'login',
      query: to.fullPath && to.fullPath !== '/' ? { redirect: to.fullPath } : {},
    }
  }
  return true
})

router.afterEach((to) => {
  const title = typeof to.meta.title === 'string' ? to.meta.title : ''
  document.title = title ? `${title} · GitHub Release Watch` : 'GitHub Release Watch'
})

export default router
