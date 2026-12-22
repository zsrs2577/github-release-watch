<script setup lang="ts">
withDefaults(
  defineProps<{
    size?: number | string
  }>(),
  {
    size: 24,
  },
)
</script>

<template>
  <svg
    class="app-brand-icon"
    :width="size"
    :height="size"
    viewBox="0 0 64 64"
    role="img"
    aria-label="GitHub Release Watch"
    focusable="false"
  >
    <title>GitHub Release Watch</title>
    <rect x="2" y="2" width="60" height="60" rx="14" fill="#24292f" />
    <path
      fill="#ffffff"
      transform="translate(8 7) scale(2.2)"
      d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.012 8.012 0 0 0 16 8c0-4.42-3.58-8-8-8z"
    />
    <circle cx="49" cy="49" r="13" fill="#ffffff" />
    <circle cx="49" cy="49" r="10.5" fill="#2da44e" />
    <path
      d="M42.5 49.5H45L47 44.5L49.6 54L51.4 49.5H55.5"
      fill="none"
      stroke="#ffffff"
      stroke-width="1.8"
      stroke-linecap="round"
      stroke-linejoin="round"
    />
  </svg>
</template>

<style scoped>
.app-brand-icon {
  display: block;
  flex-shrink: 0;
  border-radius: 22.5%;
}
</style>
