<script setup lang="ts">
import { watch } from 'vue'
import { useRoute } from 'vue-router'
import AppFooter from '@/components/layout/AppFooter.vue'
import AppHeader from '@/components/layout/AppHeader.vue'
import AppSidebar from '@/components/layout/AppSidebar.vue'
import AppTabs from '@/components/layout/AppTabs.vue'
import { useTabsStore } from '@/stores/tabs'

const route = useRoute()
const tabs = useTabsStore()

watch(
  () => route.path,
  (path) => {
    tabs.openPath(path)
  },
  { immediate: true },
)
</script>

<template>
  <div class="bg-page flex h-svh min-h-0 overflow-hidden">
    <a
      href="#main-content"
      class="focus:bg-background focus:text-foreground sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-50 focus:rounded-md focus:px-3 focus:py-2 focus:text-sm focus:shadow-md"
    >
      跳到主内容
    </a>
    <AppSidebar />
    <div class="flex min-w-0 flex-1 flex-col">
      <AppHeader />
      <AppTabs />
      <main id="main-content" class="min-h-0 flex-1 overflow-hidden p-4">
        <RouterView />
      </main>
      <AppFooter />
    </div>
  </div>
</template>
