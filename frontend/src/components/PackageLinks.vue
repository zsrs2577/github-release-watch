<script setup lang="ts">
import { NButton, NTag } from 'naive-ui'
import type { ReleasePackage } from '../api/types'
import { formatBytes } from '../utils/format'
import { notifyError, notifySuccess } from '../utils/feedback'

withDefaults(
  defineProps<{
    packages: ReleasePackage[]
    /** 跨版本聚合时显示每个安装包来自哪个版本。 */
    showVersion?: boolean
  }>(),
  { showVersion: false },
)

const platformLabels: Record<string, string> = {
  windows: 'Windows',
  linux: 'Ubuntu/Debian',
  macos: 'macOS',
  other: '其他',
}
const archLabels: Record<string, string> = {
  x64: 'x64',
  x86: 'x86',
  arm64: 'ARM64',
  universal: '通用',
  unknown: '未知架构',
}
const kindLabels: Record<string, string> = {
  installer: '安装包',
  portable: '便携包',
  archive: '压缩包',
  package: '包',
  other: '其他',
}

async function copyLink(url: string): Promise<void> {
  try {
    await navigator.clipboard.writeText(url)
    notifySuccess('已复制下载链接')
  } catch {
    notifyError('复制失败，请右键链接选择“复制链接地址”')
  }
}
</script>

<template>
  <div class="package-list">
    <div v-for="pkg in packages" :key="pkg.asset_id" class="package-row">
      <div class="package-main">
        <div class="package-title">
          <a
            class="package-link"
            :href="pkg.url"
            target="_blank"
            rel="noopener noreferrer"
            :title="pkg.name"
          >
            {{ pkg.label || pkg.name }}
          </a>
          <n-tag size="small" :bordered="false" type="info">{{ platformLabels[pkg.platform] || pkg.platform }}</n-tag>
          <n-tag size="small" :bordered="false">{{ archLabels[pkg.arch] || pkg.arch }}</n-tag>
          <n-tag size="small" :bordered="false">{{ kindLabels[pkg.kind] || pkg.kind }}</n-tag>
        </div>
        <div class="package-meta muted small">
          <span>{{ pkg.name }}</span>
          <span v-if="pkg.size">{{ formatBytes(pkg.size) }}</span>
          <span v-if="showVersion && pkg.version" class="package-version">
            版本
            <router-link
              v-if="pkg.release_id"
              class="link"
              :to="{ name: 'version-detail', params: { id: pkg.release_id } }"
            >{{ pkg.version }}</router-link>
            <template v-else>{{ pkg.version }}</template>
          </span>
        </div>
      </div>
      <n-button size="tiny" quaternary @click="copyLink(pkg.url)">复制链接</n-button>
    </div>
  </div>
</template>

<style scoped>
.package-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.package-row {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 8px 0;
  border-bottom: 1px solid var(--n-border-color, rgba(128, 128, 128, 0.16));
}
.package-row:last-child {
  border-bottom: none;
}
.package-main {
  min-width: 0;
}
.package-title {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}
.package-link {
  color: var(--n-color-target, #18a058);
  font-weight: 600;
  text-decoration: none;
  overflow-wrap: anywhere;
}
.package-link:hover {
  text-decoration: underline;
}
.package-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 4px;
  overflow-wrap: anywhere;
}
</style>
