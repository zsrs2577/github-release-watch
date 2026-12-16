<script setup lang="ts">
import { RouterLink, RouterView } from 'vue-router'
</script>

<template>
  <div class="app-shell">
    <header class="app-header">
      <RouterLink class="app-brand" to="/">GitHub Release Watch</RouterLink>
    </header>
    <main class="app-main">
      <RouterView />
    </main>
  </div>
</template>
