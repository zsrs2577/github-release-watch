<script setup lang="ts">
import { onBeforeUnmount } from 'vue'
import { RouterView } from 'vue-router'
import { useDialog, useMessage } from 'naive-ui'
import ElevateModal from './ElevateModal.vue'
import { registerFeedback, resetFeedback } from '../utils/feedback'

// 在 Naive UI Provider 内部注册全局消息/确认反馈，并挂载全局唯一的 TOTP 模态。
const message = useMessage()
const dialog = useDialog()
registerFeedback(message, dialog)

onBeforeUnmount(() => {
  resetFeedback()
})
</script>

<template>
  <RouterView />
  <ElevateModal />
</template>
