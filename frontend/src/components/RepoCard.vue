<script setup lang="ts">
import { computed } from 'vue'
import { NAlert, NButton, NTag, NTooltip } from 'naive-ui'
import type { RepoSummary } from '../api/types'
import { DEFAULT_LONG_PRESS_MS, useLongPress } from '../composables/useLongPress'
import {
  formatDateTime,
  formatDateTimeShort,
  formatRelative,
} from '../utils/format'

const props = withDefaults(
  defineProps<{
    repo: RepoSummary
    /** 在当前视角下的位置（0 起），用于上移/下移按钮禁用判断。 */
    index: number
    total: number
    now: number
    /** 是否显示上移/下移排序按钮（分组视角按组内顺序，自由排序按全局顺序）。 */
    sortable?: boolean
    movingKey?: string | null
    checkingId?: number | null
    togglingId?: number | null
    deletingId?: number | null
    errorExpanded?: boolean
    /** 分组视角下显示所属分组名；「未分组」不显示。 */
    groupLabel?: string | null
    /** 长按 ↑/↓ 的阈值（毫秒），来自设置项 `repo_move_long_press_ms`。 */
    longPressMs?: number
  }>(),
  {
    sortable: false,
    movingKey: null,
    checkingId: null,
    togglingId: null,
    deletingId: null,
    errorExpanded: false,
    groupLabel: null,
    longPressMs: DEFAULT_LONG_PRESS_MS,
  },
)

const emit = defineEmits<{
  detail: [repo: RepoSummary]
  check: [repo: RepoSummary]
  toggle: [repo: RepoSummary]
  edit: [repo: RepoSummary]
  remove: [repo: RepoSummary]
  move: [repo: RepoSummary, direction: 'up' | 'down']
  /** 长按 ↑/↓ 满 1 秒：请求打开「一次移动多位」面板。 */
  'long-press-move': [repo: RepoSummary, direction: 'up' | 'down']
  'toggle-error': [repoId: number]
}>()

// 阈值用 getter 传入，随设置变化即时生效（无需重建组件）。
const longPressThreshold = () => props.longPressMs

const upPress = useLongPress(
  () => emit('long-press-move', props.repo, 'up'),
  () => emit('move', props.repo, 'up'),
  longPressThreshold,
)

const downPress = useLongPress(
  () => emit('long-press-move', props.repo, 'down'),
  () => emit('move', props.repo, 'down'),
  longPressThreshold,
)

// 模板中的 ref 需要手动解包（来自组合函数，非顶层 ref 自动解包范围）。
const upPressing = upPress.pressing
const downPressing = downPress.pressing

const fullSlug = computed(() => `${props.repo.owner}/${props.repo.repo}`)

/** 规范化后的长按阈值（毫秒），用于提示文案与按压进度动画时长。 */
const safeLongPressMs = computed(() => {
  const ms = Number(props.longPressMs)
  return Number.isFinite(ms) && ms >= 100 ? Math.min(ms, 2000) : DEFAULT_LONG_PRESS_MS
})

/** 长按阈值的中文提示，例如「0.3 秒」。 */
const longPressHint = computed(
  () =>
    `${(safeLongPressMs.value / 1000).toFixed(safeLongPressMs.value % 1000 === 0 ? 0 : 1)} 秒`,
)

/** 仓库名过长时中间省略，避免 owner/repo 折行或撑出卡片。 */
const shortSlug = computed(() => {
  const slug = fullSlug.value
  const max = 34
  if (slug.length <= max) return slug
  const owner = props.repo.owner
  const repo = props.repo.repo
  // 优先截断仓库名（变化更多、辨识度更低的后半段）
  const keepOwner = Math.min(owner.length, Math.max(8, Math.floor(max / 2)))
  const ownerPart = owner.slice(0, keepOwner)
  const remain = max - ownerPart.length - 2 // 「/」与「…」
  const repoPart = repo.slice(0, Math.max(6, remain))
  return `${ownerPart}/${repoPart}…`
})

const nextCheckTitle = computed(() => {
  const next = props.repo.next_check_at
  if (!next) return '尚未安排下次检查'
  return `下次检查：${formatDateTime(next)}（${formatRelative(next, props.now)}）`
})

const lastCheckedTitle = computed(() => {
  const last = props.repo.last_checked_at
  return last ? `上次检查：${formatDateTime(last)}` : '尚未检查'
})

const latestReleaseTitle = computed(() => {
  const published = props.repo.latest_release?.published_at
  if (!published) return props.repo.last_version || '暂无版本'
  return `${props.repo.last_version || '—'} · ${formatDateTime(published)}`
})
</script>

<template>
  <article class="repo-card">
    <div class="repo-card-head">
      <div class="repo-card-head-main">
        <img
          v-if="repo.icon_url"
          class="repo-icon-card"
          :src="repo.icon_url"
          :alt="`${repo.name} 图标`"
          loading="lazy"
        />
        <div class="repo-card-title">
          <router-link
            class="link-strong repo-name"
            :to="{ name: 'repo-detail', params: { id: repo.id } }"
          >
            {{ repo.name }}
          </router-link>
          <div class="repo-slug small">
            <n-tooltip trigger="hover" :delay="300">
              <template #trigger>
                <a
                  class="link repo-slug-link"
                  :href="repo.url"
                  target="_blank"
                  rel="noopener noreferrer"
                  :title="`在 GitHub 打开 ${fullSlug}`"
                >{{ shortSlug }}</a>
              </template>
              在 GitHub 打开 {{ fullSlug }}
            </n-tooltip>
            <a
              v-if="repo.homepage_url"
              class="repo-homepage-link"
              :href="repo.homepage_url"
              target="_blank"
              rel="noopener noreferrer"
              title="打开官网"
              aria-label="打开官网"
            >
              <svg viewBox="0 0 16 16" width="12" height="12" aria-hidden="true">
                <path
                  fill="currentColor"
                  d="M10 1h5v5h-2V3.41L7.7 8.71 6.29 7.3 11.59 2H10V1ZM2 3h5v2H4v7h7V9h2v6H2V3Z"
                />
              </svg>
            </a>
          </div>
          <div v-if="groupLabel" class="repo-group-line">
            <n-tag size="small" :bordered="false" type="info">{{ groupLabel }}</n-tag>
          </div>
        </div>
      </div>
      <div class="repo-card-head-right">
        <div class="tag-group">
          <n-tag :type="repo.enabled ? 'success' : 'default'" size="small" :bordered="false">
            {{ repo.enabled ? '已启用' : '已停用' }}
          </n-tag>
          <router-link
            v-if="repo.pending_reviews > 0"
            class="link"
            :to="{ name: 'review', query: { repo_id: repo.id } }"
          >
            <n-tag type="warning" size="small" :bordered="false">待审 {{ repo.pending_reviews }}</n-tag>
          </router-link>
          <button
            v-if="repo.last_error"
            type="button"
            class="repo-error-toggle"
            :aria-expanded="errorExpanded"
            :title="errorExpanded ? '收起错误详情' : '查看错误详情'"
            @click="emit('toggle-error', repo.id)"
          >
            <n-tag type="error" size="small" :bordered="false">
              错误 {{ errorExpanded ? '▴' : '▾' }}
            </n-tag>
          </button>
        </div>
      </div>
    </div>

    <div class="repo-info">
      <div class="repo-info-row">
        <span class="info-label">最近版本</span>
        <n-tooltip trigger="hover" :delay="300">
          <template #trigger>
            <span class="info-value info-value--clamp">{{ repo.last_version || '—' }}</span>
          </template>
          {{ latestReleaseTitle }}
        </n-tooltip>
        <span class="info-value info-value--aux">
          <template v-if="repo.latest_release?.published_at">
            {{ formatDateTimeShort(repo.latest_release.published_at) }}
          </template>
        </span>
      </div>
      <div class="repo-info-row repo-info-row--checks">
        <n-tooltip trigger="hover" :delay="300">
          <template #trigger>
            <span class="info-chip">
              <span class="info-chip-label">上次</span>
              <span class="info-chip-value">{{ formatDateTimeShort(repo.last_checked_at) }}</span>
            </span>
          </template>
          {{ lastCheckedTitle }}
        </n-tooltip>
        <n-tooltip trigger="hover" :delay="300">
          <template #trigger>
            <span class="info-chip">
              <span class="info-chip-label">下次</span>
              <span class="info-chip-value">{{ formatDateTimeShort(repo.next_check_at) }}</span>
            </span>
          </template>
          {{ nextCheckTitle }}
        </n-tooltip>
      </div>
    </div>

    <n-alert v-if="repo.last_error && errorExpanded" type="error" :bordered="false" class="repo-error">
      最近错误：{{ repo.last_error }}
    </n-alert>

    <div class="repo-actions">
      <n-button size="small" type="primary" secondary @click="emit('detail', repo)">详情</n-button>
      <n-button
        size="small"
        :loading="checkingId === repo.id"
        :disabled="checkingId !== null && checkingId !== repo.id"
        @click="emit('check', repo)"
      >
        手动检查
      </n-button>
      <n-button
        size="small"
        :loading="togglingId === repo.id"
        :disabled="togglingId !== null && togglingId !== repo.id"
        @click="emit('toggle', repo)"
      >
        {{ repo.enabled ? '停用' : '启用' }}
      </n-button>
      <n-button size="small" @click="emit('edit', repo)">编辑</n-button>
      <template v-if="sortable">
        <!-- 长按手势绑定在外层包裹元素上：n-button 不透传原生 pointer 事件。 -->
        <span
          class="move-btn-wrap"
          :class="{ 'move-btn-wrap--pressing': upPressing }"
          :style="{ '--grw-press-ms': `${safeLongPressMs}ms` }"
          v-on="upPress.handlers"
        >
          <n-button
            size="small"
            quaternary
            :loading="movingKey === `${repo.id}:up`"
            :disabled="index === 0 || movingKey !== null"
            :title="`上移一位（长按 ${longPressHint} 可指定一次移动多位）`"
            aria-label="上移一位"
          >
            ↑
          </n-button>
        </span>
        <span
          class="move-btn-wrap"
          :class="{ 'move-btn-wrap--pressing': downPressing }"
          :style="{ '--grw-press-ms': `${safeLongPressMs}ms` }"
          v-on="downPress.handlers"
        >
          <n-button
            size="small"
            quaternary
            :loading="movingKey === `${repo.id}:down`"
            :disabled="index === props.total - 1 || movingKey !== null"
            :title="`下移一位（长按 ${longPressHint} 可指定一次移动多位）`"
            aria-label="下移一位"
          >
            ↓
          </n-button>
        </span>
      </template>
      <n-button
        size="small"
        type="error"
        ghost
        :loading="deletingId === repo.id"
        :disabled="deletingId !== null && deletingId !== repo.id"
        @click="emit('remove', repo)"
      >
        删除
      </n-button>
    </div>
  </article>
</template>
