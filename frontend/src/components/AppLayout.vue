<script setup lang="ts">
import { computed, h, onMounted, ref, watch, type Component } from 'vue'
import { RouterLink, RouterView, useRoute, useRouter } from 'vue-router'
import {
  NButton,
  NDrawer,
  NDrawerContent,
  NIcon,
  NMenu,
  NTag,
  type MenuOption,
} from 'naive-ui'
import {
  CheckmarkDoneOutline,
  DocumentTextOutline,
  GitNetworkOutline,
  HomeOutline,
  LogOutOutline,
  MenuOutline,
  PulseOutline,
  SearchOutline,
  SettingsOutline,
  ShieldCheckmarkOutline,
} from '@vicons/ionicons5'
import { useAppStore } from '../stores/app'
import AppBrandIcon from './AppBrandIcon.vue'
import { isElevatedUntil, useSessionStore } from '../stores/session'
import { useNow } from '../composables/useNow'
import { confirmAction, notifyError, notifySuccess } from '../utils/feedback'
import { formatTime } from '../utils/format'

const route = useRoute()
const router = useRouter()
const session = useSessionStore()
const app = useAppStore()

const drawerOpen = ref(false)
const loggingOut = ref(false)
const now = useNow(10_000)

const elevatedActive = computed(() => isElevatedUntil(session.elevatedUntil, now.value))
const pageTitle = computed(() => (typeof route.meta.title === 'string' ? route.meta.title : '总览'))

const activeMenu = computed(() => {
  const active = route.meta.activeMenu
  if (typeof active === 'string') return active
  return route.path
})

function renderIcon(icon: Component) {
  return () => h(NIcon, null, { default: () => h(icon) })
}

const menuOptions: MenuOption[] = [
  {
    type: 'group',
    label: '监控',
    key: 'group-monitor',
    children: [
      { label: '总览', key: '/', icon: renderIcon(HomeOutline) },
      { label: '仓库', key: '/repos', icon: renderIcon(GitNetworkOutline) },
      { label: '待审队列', key: '/review', icon: renderIcon(CheckmarkDoneOutline) },
      { label: '搜索', key: '/search', icon: renderIcon(SearchOutline) },
    ],
  },
  {
    type: 'group',
    label: '内容',
    key: 'group-content',
    children: [{ label: '日报', key: '/reports', icon: renderIcon(DocumentTextOutline) }],
  },
  {
    type: 'group',
    label: '系统',
    key: 'group-system',
    children: [
      { label: '运行记录', key: '/runs', icon: renderIcon(PulseOutline) },
      { label: '审计日志', key: '/audit-log', icon: renderIcon(ShieldCheckmarkOutline) },
      { label: '设置', key: '/settings', icon: renderIcon(SettingsOutline) },
    ],
  },
]

function handleMenuSelect(key: string | number): void {
  drawerOpen.value = false
  const target = String(key)
  if (target !== route.path) void router.push(target)
}

watch(
  () => route.fullPath,
  () => {
    drawerOpen.value = false
  },
)

async function handleLogout(): Promise<void> {
  const ok = await confirmAction({
    title: '退出登录',
    content: '确定要退出当前会话吗？',
    positiveText: '退出登录',
    negativeText: '取消',
    type: 'warning',
  })
  if (!ok) return
  loggingOut.value = true
  try {
    await session.logout()
    notifySuccess('已退出登录')
  } catch (error) {
    notifyError(error)
  } finally {
    loggingOut.value = false
    await router.replace({ name: 'login' })
  }
}

onMounted(() => {
  void app.loadHealthz()
})
</script>

<template>
  <div class="app-layout">
    <header class="app-topbar">
      <div class="topbar-left">
        <n-button
          class="menu-toggle"
          quaternary
          circle
          aria-label="打开导航菜单"
          @click="drawerOpen = true"
        >
          <template #icon>
            <n-icon><MenuOutline /></n-icon>
          </template>
        </n-button>
        <router-link class="brand-link" to="/">
          <app-brand-icon :size="26" />
          <span class="brand-name">GitHub Release Watch</span>
        </router-link>
        <span class="topbar-page-title">{{ pageTitle }}</span>
      </div>
      <div class="topbar-right">
        <n-tag v-if="elevatedActive" type="success" size="small" :bordered="false">
          已二次验证 · 有效至 {{ formatTime(session.elevatedUntil) }}
        </n-tag>
        <n-tag v-else type="default" size="small" :bordered="false">敏感操作需 TOTP</n-tag>
        <span class="version-info">
          前端 v{{ app.frontendVersion }} · 后端 v{{ app.backendVersion || '—' }}
        </span>
        <n-button quaternary size="small" :loading="loggingOut" @click="handleLogout">
          <template #icon>
            <n-icon><LogOutOutline /></n-icon>
          </template>
          <span class="logout-label">退出登录</span>
        </n-button>
      </div>
    </header>

    <div class="app-body">
      <aside class="app-sider">
        <div class="sider-header">
          <div class="sider-brand"><app-brand-icon :size="22" /><span>GitHub Release Watch</span></div>
          <div class="sider-subtitle">版本监控与中文审核整理</div>
        </div>
        <div class="sider-menu">
          <n-menu :options="menuOptions" :value="activeMenu" @update:value="handleMenuSelect" />
        </div>
        <div class="sider-footer">
          <div class="sider-meta">前端 <code>v{{ app.frontendVersion }}</code></div>
          <div class="sider-meta">后端 <code>v{{ app.backendVersion || '—' }}</code></div>
          <div class="sider-meta sider-elevate" :class="{ 'is-elevated': elevatedActive }">
            <template v-if="elevatedActive">二次验证有效至 {{ formatTime(session.elevatedUntil) }}</template>
            <template v-else>尚未通过二次验证</template>
          </div>
        </div>
      </aside>

      <main class="app-content">
        <div class="app-content-inner">
          <RouterView />
        </div>
      </main>
    </div>

    <n-drawer v-model:show="drawerOpen" placement="left" :width="280">
      <n-drawer-content title="GitHub Release Watch" :native-scrollbar="false" closable>
        <n-menu :options="menuOptions" :value="activeMenu" @update:value="handleMenuSelect" />
        <template #footer>
          <div class="drawer-footer">
            <n-tag v-if="elevatedActive" type="success" size="small" :bordered="false">
              已二次验证 · 至 {{ formatTime(session.elevatedUntil) }}
            </n-tag>
            <n-tag v-else type="default" size="small" :bordered="false">敏感操作需 TOTP</n-tag>
            <div class="sider-meta">前端 <code>v{{ app.frontendVersion }}</code> · 后端 <code>v{{ app.backendVersion || '—' }}</code></div>
          </div>
        </template>
      </n-drawer-content>
    </n-drawer>
  </div>
</template>
