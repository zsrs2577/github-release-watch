<script setup lang="ts">
import { NEmpty, NTag } from 'naive-ui'
import type { JobItem } from '../api/types'
import {
  auditJobStatusLabels,
  auditJobStatusTagTypes,
  jobKindLabel,
  jobTriggerLabel,
} from '../utils/labels'
import { formatDateTime, formatNumber, truncate } from '../utils/format'

const props = withDefaults(
  defineProps<{
    jobs: JobItem[]
    showRepo?: boolean
    emptyText?: string
  }>(),
  {
    showRepo: true,
    emptyText: '暂无任务记录',
  },
)
</script>

<template>
  <div v-if="props.jobs.length === 0" class="run-table-empty">
    <n-empty :description="props.emptyText" size="small" />
  </div>
  <div v-else class="table-wrap">
    <table class="data-table run-table">
      <thead>
        <tr>
          <th>更新时间</th>
          <th>任务类型</th>
          <th v-if="props.showRepo">仓库</th>
          <th>版本</th>
          <th>触发</th>
          <th>状态</th>
          <th class="num">尝试次数</th>
          <th>最近错误</th>
          <th>详情</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="job in props.jobs" :key="job.id">
          <td>
            <div>{{ formatDateTime(job.updated_at) }}</div>
            <div class="muted small">
              <router-link class="link" :to="{ name: 'job-detail', params: { id: job.id } }">
                #{{ job.id }}
              </router-link>
              · 创建 {{ formatDateTime(job.created_at) }}
              <template v-if="job.leased_until"> · 租约至 {{ formatDateTime(job.leased_until) }}</template>
            </div>
          </td>
          <td class="nowrap">
            <span :title="job.kind">{{ jobKindLabel(job.kind) }}</span>
          </td>
          <td v-if="props.showRepo">
            <router-link
              v-if="job.repo_id"
              class="link"
              :to="{ name: 'repo-detail', params: { id: job.repo_id } }"
            >
              {{ job.repo_name || `仓库 #${job.repo_id}` }}
            </router-link>
            <span v-else class="muted">—</span>
          </td>
          <td>
            <router-link
              v-if="job.release_id && job.version"
              class="link"
              :to="{ name: 'version-detail', params: { id: job.release_id } }"
            >
              {{ job.version }}
            </router-link>
            <span v-else class="muted">—</span>
          </td>
          <td class="nowrap">{{ jobTriggerLabel(job.kind, job.trigger) }}</td>
          <td>
            <n-tag
              :type="auditJobStatusTagTypes[job.status] ?? 'default'"
              size="small"
              :bordered="false"
            >
              {{ auditJobStatusLabels[job.status] ?? job.status }}
            </n-tag>
          </td>
          <td class="num">{{ formatNumber(job.attempts) }}</td>
          <td class="error-cell">
            <span v-if="job.last_error" :title="job.last_error" class="text-danger">
              {{ truncate(job.last_error, 48) }}
            </span>
            <span v-else class="muted">—</span>
          </td>
          <td class="nowrap">
            <router-link class="link" :to="{ name: 'job-detail', params: { id: job.id } }">
              查看
            </router-link>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
</template>
