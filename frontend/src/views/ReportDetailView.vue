<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { NAlert, NButton, NCard, NCollapse, NCollapseItem, NEmpty, NSpin } from 'naive-ui'
import PageHeader from '../components/PageHeader.vue'
import MarkdownView from '../components/MarkdownView.vue'
import { isApiError } from '../api/client'
import { reportsApi } from '../api/endpoints'
import type { ReportDetail } from '../api/types'
import { errorText, notifyError, notifySuccess } from '../utils/feedback'
import { formatDateTime, formatNumber } from '../utils/format'
import { goBackOr } from '../utils/navigation'

const route = useRoute()
const router = useRouter()

const date = computed(() => String(route.params.date ?? ''))
const report = ref<ReportDetail | null>(null)
const loading = ref(true)
const refreshing = ref(false)
const error = ref('')
const notFound = ref(false)
const downloading = ref(false)

async function load(silent = false): Promise<void> {
  const target = date.value
  if (!/^\d{4}-\d{2}-\d{2}$/.test(target)) {
    notFound.value = true
    error.value = '无效的日期格式'
    loading.value = false
    return
  }
  if (!silent) loading.value = true
  if (silent) refreshing.value = true
  try {
    const response = await reportsApi.get(target)
    if (target !== date.value) return
    report.value = response
    error.value = ''
    notFound.value = false
  } catch (caught) {
    if (target !== date.value) return
    error.value = errorText(caught)
    notFound.value = isApiError(caught) && (caught.status === 404 || caught.code === 'REPORT_NOT_FOUND')
    report.value = null
  } finally {
    if (target === date.value) {
      loading.value = false
      refreshing.value = false
    }
  }
}

async function download(): Promise<void> {
  if (downloading.value) return
  downloading.value = true
  try {
    const filename = await reportsApi.download(date.value, `report-${date.value}.md`)
    notifySuccess(`已开始下载日报：${filename}`)
  } catch (caught) {
    notifyError(caught)
  } finally {
    downloading.value = false
  }
}

watch(
  () => route.params.date,
  () => {
    if (route.name !== 'report-detail') return
    report.value = null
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
      :title="`日报 · ${date}`"
      description="当日审核通过的版本汇总报告；可在线阅读 Markdown、查看条目并下载。"
      :back-to="{ name: 'reports' }"
      back-label="返回日报列表"
    >
      <template #actions>
        <n-button :loading="downloading" @click="download">下载 Markdown</n-button>
        <n-button :loading="refreshing" @click="load(true)">刷新</n-button>
      </template>
    </PageHeader>

    <div v-if="loading" class="center-state">
      <n-spin size="medium" />
      <p class="muted">正在加载日报…</p>
    </div>

    <div v-else-if="notFound" class="empty-card">
      <n-empty :description="`${date} 暂无日报（该日期没有审核通过的版本）`">
        <template #extra>
          <n-button type="primary" @click="goBackOr(router, { name: 'reports' })">返回</n-button>
        </template>
      </n-empty>
    </div>

    <n-alert v-else-if="error && !report" type="error" :bordered="false" title="加载日报失败">
      {{ error }}
      <div class="alert-actions">
        <n-button size="small" @click="load()">重试</n-button>
      </div>
    </n-alert>

    <template v-else-if="report">
      <n-alert v-if="error" type="warning" :bordered="false" class="mb-12">
        刷新日报失败：{{ error }}
      </n-alert>

      <n-card title="报告内容" size="small" :bordered="true" class="mb-16">
        <template #header-extra>
          <span class="muted small">{{ formatNumber(report.entries.length) }} 个版本</span>
        </template>
        <MarkdownView :source="report.markdown" empty-text="（报告内容为空）" />
      </n-card>

      <n-card title="收录版本" size="small" :bordered="true">
        <n-empty v-if="report.entries.length === 0" description="该日报没有收录版本" size="small" />
        <div v-else class="report-entries">
          <article v-for="entry in report.entries" :key="entry.version_id" class="report-entry">
            <div class="report-entry-head">
              <div class="report-entry-title">
                <router-link class="link-strong version-number" :to="{ name: 'version-detail', params: { id: entry.version_id } }">
                  {{ entry.version }}
                </router-link>
                <router-link class="link" :to="{ name: 'repo-detail', params: { id: entry.repo_id } }">
                  {{ entry.repo_name }}
                </router-link>
                <n-tag size="small" :bordered="false">已通过</n-tag>
              </div>
              <div class="report-entry-side muted small">
                <span>发布时间：{{ formatDateTime(entry.published_at) }}</span>
                <a
                  v-if="entry.source_url"
                  class="link"
                  :href="entry.source_url"
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  发布页 ↗
                </a>
              </div>
            </div>
            <n-collapse v-if="entry.final_md" class="mt-8">
              <n-collapse-item title="查看定稿内容" name="final">
                <MarkdownView :source="entry.final_md" />
              </n-collapse-item>
            </n-collapse>
            <p v-else class="muted small mt-8">该条目没有定稿内容。</p>
          </article>
        </div>
      </n-card>
    </template>
  </div>
</template>
