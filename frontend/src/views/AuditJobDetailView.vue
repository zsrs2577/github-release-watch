<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { NAlert, NButton, NCard, NEmpty, NSpin, NTag } from 'naive-ui'
import PageHeader from '../components/PageHeader.vue'
import { isApiError } from '../api/client'
import { jobsApi } from '../api/endpoints'
import type { JobDetail } from '../api/types'
import { errorText } from '../utils/feedback'
import { formatDateTime, formatNumber, prettyJson } from '../utils/format'
import {
  auditJobStatusLabels,
  auditJobStatusTagTypes,
  jobKindLabel,
  jobTriggerLabel,
} from '../utils/labels'
import { goBackOr } from '../utils/navigation'

const route = useRoute()
const router = useRouter()
const jobId = computed(() => Number(route.params.id))

const job = ref<JobDetail | null>(null)
const loading = ref(true)
const refreshing = ref(false)
const error = ref('')
const notFound = ref(false)

async function load(silent = false): Promise<void> {
  const target = jobId.value
  if (!Number.isInteger(target) || target <= 0) {
    notFound.value = true
    job.value = null
    loading.value = false
    return
  }
  if (!silent) loading.value = true
  if (silent) refreshing.value = true
  try {
    const response = await jobsApi.get(target)
    if (target !== jobId.value) return
    job.value = response
    error.value = ''
    notFound.value = false
  } catch (caught) {
    if (target !== jobId.value) return
    job.value = null
    error.value = errorText(caught)
    notFound.value = isApiError(caught) && caught.status === 404
  } finally {
    if (target === jobId.value) {
      loading.value = false
      refreshing.value = false
    }
  }
}

watch(
  () => route.params.id,
  () => {
    if (route.name !== 'job-detail') return
    job.value = null
    void load()
  },
)

onMounted(() => {
  void load()
})
</script>

<template>
  <div class="page">
    <PageHeader
      :title="job ? `任务 #${job.id} · ${jobKindLabel(job.kind)}` : '任务详情'"
      description="查看单条后台任务（抓取/审核/安装包/简介等）的完整状态、尝试次数、时间/租约、最近错误与任务载荷。"
      :back-to="{ name: 'run-records', query: { tab: 'jobs' } }"
      back-label="返回全部记录"
    >
      <template #actions>
        <n-button
          v-if="job?.release_id"
          quaternary
          @click="router.push({ name: 'version-detail', params: { id: job.release_id } })"
        >
          查看版本
        </n-button>
        <n-button
          v-if="job?.repo_id"
          quaternary
          @click="router.push({ name: 'repo-detail', params: { id: job.repo_id } })"
        >
          查看仓库
        </n-button>
        <n-button :loading="refreshing" @click="load(true)">刷新</n-button>
      </template>
    </PageHeader>

    <div v-if="loading" class="center-state">
      <n-spin size="medium" />
      <p class="muted">正在加载任务详情…</p>
    </div>

    <div v-else-if="notFound" class="empty-card">
      <n-empty description="任务不存在">
        <template #extra>
          <n-button type="primary" @click="goBackOr(router, { name: 'run-records', query: { tab: 'jobs' } })">返回全部记录</n-button>
        </template>
      </n-empty>
    </div>

    <n-alert v-else-if="error && !job" type="error" :bordered="false" title="加载任务详情失败">
      {{ error }}
      <div class="alert-actions">
        <n-button size="small" @click="load()">重试</n-button>
      </div>
    </n-alert>

    <template v-else-if="job">
      <n-alert v-if="error" type="warning" :bordered="false" class="mb-12">
        刷新任务详情失败：{{ error }}
      </n-alert>

      <n-card size="small" title="任务详情" :bordered="true" class="mb-16">
        <div class="detail-grid">
          <div class="detail-item">
            <span class="detail-label">任务</span>
            <span>#{{ job.id }}</span>
          </div>
          <div class="detail-item">
            <span class="detail-label">任务类型</span>
            <span>{{ jobKindLabel(job.kind) }} <span class="muted small">（{{ job.kind }}）</span></span>
          </div>
          <div class="detail-item">
            <span class="detail-label">状态</span>
            <n-tag
              :type="auditJobStatusTagTypes[job.status] ?? 'default'"
              size="small"
              :bordered="false"
            >
              {{ auditJobStatusLabels[job.status] ?? job.status }}
            </n-tag>
          </div>
          <div class="detail-item">
            <span class="detail-label">仓库</span>
            <router-link
              v-if="job.repo_id"
              class="link"
              :to="{ name: 'repo-detail', params: { id: job.repo_id } }"
            >
              {{ job.repo_name || `仓库 #${job.repo_id}` }}
            </router-link>
            <span v-else class="muted">—</span>
          </div>
          <div class="detail-item">
            <span class="detail-label">版本</span>
            <router-link
              v-if="job.release_id"
              class="link"
              :to="{ name: 'version-detail', params: { id: job.release_id } }"
            >
              {{ job.version || `版本 #${job.release_id}` }}
            </router-link>
            <span v-else class="muted">—</span>
          </div>
          <div class="detail-item">
            <span class="detail-label">触发方式</span>
            <span>{{ jobTriggerLabel(job.kind, job.trigger) }}</span>
          </div>
          <div class="detail-item">
            <span class="detail-label">尝试次数</span>
            <span>{{ formatNumber(job.attempts) }}</span>
          </div>
          <div class="detail-item">
            <span class="detail-label">优先级</span>
            <span>{{ formatNumber(job.priority) }}</span>
          </div>
          <div class="detail-item">
            <span class="detail-label">创建时间</span>
            <span>{{ formatDateTime(job.created_at) }}</span>
          </div>
          <div class="detail-item">
            <span class="detail-label">更新时间</span>
            <span>{{ formatDateTime(job.updated_at) }}</span>
          </div>
          <div class="detail-item">
            <span class="detail-label">可用时间</span>
            <span>{{ formatDateTime(job.available_at) }}</span>
          </div>
          <div class="detail-item">
            <span class="detail-label">租约到期</span>
            <span>{{ formatDateTime(job.leased_until) }}</span>
          </div>
        </div>
      </n-card>

      <n-card size="small" title="最近错误" :bordered="true" class="mb-16">
        <pre v-if="job.last_error" class="code-block detail-code-block">{{ job.last_error }}</pre>
        <span v-else class="muted">该任务没有错误信息。</span>
      </n-card>

      <n-card size="small" title="任务载荷（payload）" :bordered="true">
        <template #header-extra>
          <span class="muted small">完整记录</span>
        </template>
        <pre class="code-block detail-code-block">{{ prettyJson(job.payload) }}</pre>
      </n-card>
    </template>
  </div>
</template>
