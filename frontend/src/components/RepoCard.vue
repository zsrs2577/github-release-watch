<script setup lang="ts">
import { NAlert, NButton, NTag } from 'naive-ui'
import type { RepoSummary } from '../api/types'
import { formatDateTime, formatRelative } from '../utils/format'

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
  }>(),
  {
    sortable: false,
    movingKey: null,
    checkingId: null,
    togglingId: null,
    deletingId: null,
    errorExpanded: false,
    groupLabel: null,
  },
)

const emit = defineEmits<{
  detail: [repo: RepoSummary]
  check: [repo: RepoSummary]
  toggle: [repo: RepoSummary]
  edit: [repo: RepoSummary]
  remove: [repo: RepoSummary]
  move: [repo: RepoSummary, direction: 'up' | 'down']
  'toggle-error': [repoId: number]
}>()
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
            <a
              class="link repo-slug-link"
              :href="repo.url"
              target="_blank"
              rel="noopener noreferrer"
              :title="`在 GitHub 打开 ${repo.owner}/${repo.repo}`"
            >{{ repo.owner }}/{{ repo.repo }}</a>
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
            <n-tag v-if="groupLabel" size="small" :bordered="false" type="info">{{ groupLabel }}</n-tag>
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
        <span class="info-value">
          {{ repo.last_version || '—' }}
          <template v-if="repo.latest_release?.published_at">
            · {{ formatDateTime(repo.latest_release.published_at) }}
          </template>
        </span>
      </div>
      <div class="repo-info-row">
        <span class="info-label">上次检查</span>
        <span class="info-value">{{ formatDateTime(repo.last_checked_at) }}</span>
      </div>
      <div class="repo-info-row">
        <span class="info-label">下次检查</span>
        <span class="info-value">
          <template v-if="repo.next_check_at">
            {{ formatDateTime(repo.next_check_at) }}（{{ formatRelative(repo.next_check_at, now) }}）
          </template>
          <template v-else>—</template>
        </span>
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
        <n-button
          size="small"
          quaternary
          :loading="movingKey === `${repo.id}:up`"
          :disabled="index === 0 || movingKey !== null"
          title="上移一位"
          aria-label="上移一位"
          @click="emit('move', repo, 'up')"
        >
          ↑
        </n-button>
        <n-button
          size="small"
          quaternary
          :loading="movingKey === `${repo.id}:down`"
          :disabled="index === props.total - 1 || movingKey !== null"
          title="下移一位"
          aria-label="下移一位"
          @click="emit('move', repo, 'down')"
        >
          ↓
        </n-button>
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
