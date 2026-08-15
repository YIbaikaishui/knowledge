<script setup lang="ts">
import { Bell, Maximize2, Menu, Search } from '@lucide/vue'
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import UserMenu from '@/components/layout/UserMenu.vue'
import { findNavGroup, findNavItem } from '@/config/nav'
import { useLayoutStore } from '@/stores/layout'
import { cn } from '@/lib/utils'

const route = useRoute()
const layout = useLayoutStore()

const crumbs = computed(() => {
  const trail = ['首页']
  const group = findNavGroup(route.path)
  if (group) {
    trail.push(group.title)
  }
  const item = findNavItem(route.path)
  if (item) {
    trail.push(item.title)
  }
  return trail
})

function toggleFullscreen() {
  if (document.fullscreenElement) {
    void document.exitFullscreen()
    return
  }
  void document.documentElement.requestFullscreen()
}
</script>

<template>
  <header class="bg-background flex h-12 shrink-0 items-center gap-3 border-b px-3">
    <button
      type="button"
      class="hover:bg-muted flex size-8 cursor-pointer items-center justify-center rounded-md transition-colors"
      :aria-label="layout.sidebarCollapsed ? '展开侧边栏' : '收起侧边栏'"
      @click="layout.toggleSidebar()"
    >
      <Menu class="size-4.5" />
    </button>

    <nav class="flex min-w-0 items-center gap-1.5 text-sm" aria-label="面包屑">
      <template v-for="(crumb, index) in crumbs" :key="crumb">
        <span v-if="index > 0" class="text-muted-foreground/60" aria-hidden="true">/</span>
        <span
          :class="
            cn(
              'truncate',
              index === crumbs.length - 1 ? 'text-foreground' : 'text-muted-foreground',
            )
          "
        >
          {{ crumb }}
        </span>
      </template>
    </nav>

    <div class="ml-auto flex items-center gap-0.5">
      <button
        type="button"
        class="hover:bg-muted flex size-8 cursor-pointer items-center justify-center rounded-md transition-colors"
        aria-label="搜索"
      >
        <Search class="size-4" />
      </button>
      <button
        type="button"
        class="hover:bg-muted relative flex size-8 cursor-pointer items-center justify-center rounded-md transition-colors"
        aria-label="通知"
      >
        <Bell class="size-4" />
        <span
          class="bg-destructive absolute top-1 right-1 size-1.5 rounded-full"
          aria-hidden="true"
        />
      </button>
      <button
        type="button"
        class="hover:bg-muted flex size-8 cursor-pointer items-center justify-center rounded-md transition-colors"
        aria-label="全屏"
        @click="toggleFullscreen"
      >
        <Maximize2 class="size-4" />
      </button>
      <UserMenu />
    </div>
  </header>
</template>
