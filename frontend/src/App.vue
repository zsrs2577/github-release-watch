<script setup lang="ts">
import {
  NConfigProvider,
  NDialogProvider,
  NMessageProvider,
  NNotificationProvider,
  dateZhCN,
  zhCN,
  type GlobalThemeOverrides,
} from 'naive-ui'
import AppContent from './components/AppContent.vue'

// 浅色主题 + 统一的品牌主色与圆角风格。
const themeOverrides: GlobalThemeOverrides = {
  common: {
    primaryColor: '#1f6feb',
    primaryColorHover: '#388bfd',
    primaryColorPressed: '#1a5fd0',
    primaryColorSuppl: '#388bfd',
    infoColor: '#1f6feb',
    infoColorHover: '#388bfd',
    infoColorPressed: '#1a5fd0',
    infoColorSuppl: '#388bfd',
    borderRadius: '8px',
    borderRadiusSmall: '6px',
    fontFamily:
      "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif",
    fontFamilyMono: "ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, 'Liberation Mono', monospace",
  },
}
</script>

<template>
  <n-config-provider :locale="zhCN" :date-locale="dateZhCN" :theme-overrides="themeOverrides">
    <n-message-provider placement="top" :max="3">
      <n-dialog-provider>
        <n-notification-provider>
          <app-content />
        </n-notification-provider>
      </n-dialog-provider>
    </n-message-provider>
  </n-config-provider>
</template>
