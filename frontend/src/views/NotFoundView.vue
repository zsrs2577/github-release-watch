<script setup lang="ts">
import { useRouter } from 'vue-router'
import { NButton, NResult, NSpace } from 'naive-ui'

const router = useRouter()

function goHome(): void {
  void router.push({ name: 'overview' })
}

function goBack(): void {
  router.back()
}
</script>

<template>
  <div class="auth-page">
    <div class="auth-card not-found-card">
      <n-result
        status="404"
        title="页面不存在"
        description="你访问的页面不存在，可能已被移动或删除。"
      >
        <template #footer>
          <n-space justify="center">
            <n-button @click="goBack">返回上一页</n-button>
            <n-button type="primary" @click="goHome">返回首页</n-button>
          </n-space>
        </template>
      </n-result>
    </div>
  </div>
</template>
