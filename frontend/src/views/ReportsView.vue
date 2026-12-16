<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { NAlert, NButton, NEmpty, NSpin, NTag } from 'naive-ui'
import PageHeader from '../components/PageHeader.vue'
import { reportsApi } from '../api/endpoints'
import type { ReportListItem } from '../api/types'
import { errorText, notifyError, notifySuccess } from '../utils/feedback'
import { formatNumber } from '../utils/format'

const router = useRouter()

const reports = ref<ReportListItem[]>([])
const loading = ref(true)
const refreshing = ref(false)
const error = ref('')
const downloadingDate = ref<string | null>(null)

async function load(silent = false): Promise<void> {
  if (!silent) loading.value = true
  if (silent) refreshing.value = true
  try {
    const response = await reportsApi.list()
    reports.value = response.items
    error.value = ''
  } catch (caught) {
    error.value = errorText(caught)
  } finally {
    loading.value = false
    refreshing.value = false
  }
}

function openReport(date: string): void {
  void router.push({ name: 'report-detail', params: { date } })
}

async function download(date: string): Promise<void> {
  if (downloadingDate.value !== null) return
  downloadingDate.value = date
  try {
    const filename = await reportsApi.download(date, `report-${date}.md`)
    notifySuccess(`已开始下载日报：${filename}`)
  } catch (caught) {
    notifyError(caught)
  } finally {
    downloadingDate.value = null
  }
}

onMounted(() => {
  void load()
})
</script>

<template>
  <div class="page">
    <PageHeader
      title="日报"
      description="每日发布报告：按站点时区把审核通过的版本汇总为 Markdown 报告，可在线阅读或下载。"
    >
      <template #actions>
        <n-button :loading="refreshing" @click="load(true)">刷新</n-button>
      </template>
    </PageHeader>

    <div v-if="loading" class="center-state">
      <n-spin size="medium" />
      <p class="muted">正在加载日报列表…</p>
    </div>

    <n-alert v-else-if="error && reports.length === 0" type="error" :bordered="false" title="加载日报列表失败">
      {{ error }}
      <div class="alert-actions">
        <n-button size="small" @click="load()">重试</n-button>
      </div>
    </n-alert>

    <template v-else>
      <n-alert v-if="error" type="warning" :bordered="false" class="mb-12">
        刷新日报列表失败：{{ error }}
      </n-alert>

      <div v-if="reports.length === 0" class="empty-card">
        <n-empty description="暂无日报">
          <template #extra>
            <p class="muted">版本审核通过后，会按发布时间（站点时区）自动归入每日报告。</p>
          </template>
        </n-empty>
      </div>

      <template v-else>
        <p class="list-summary muted">共 {{ reports.length }} 份日报</p>
        <div class="report-list">
          <article
            v-for="report in reports"
            :key="report.date"
            class="report-row"
            role="link"
            tabindex="0"
            @click="openReport(report.date)"
            @keyup.enter="openReport(report.date)"
          >
            <div class="report-row-main">
              <div class="report-date">{{ report.date }}</div>
              <div class="tag-group">
                <n-tag size="small" :bordered="false">{{ formatNumber(report.count) }} 个版本</n-tag>
                <n-tag size="small" :bordered="false">{{ formatNumber(report.repo_count) }} 个仓库</n-tag>
              </div>
            </div>
            <div class="report-row-actions">
              <n-button size="small" type="primary" secondary @click.stop="openReport(report.date)">查看</n-button>
              <n-button size="small" :loading="downloadingDate === report.date" @click.stop="download(report.date)">
                下载 Markdown
              </n-button>
            </div>
          </article>
        </div>
      </template>
    </template>
  </div>
</template>
