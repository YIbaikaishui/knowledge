<script setup lang="ts">
import { Bell, Maximize2, Menu, Search } from '@lucide/vue'
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import UserMenu from '@/components/layout/UserMenu.vue'
import { APP_NAME } from '@/config/brand'
import { findNavGroup, findNavItem } from '@/config/nav'
import { useLayoutStore } from '@/stores/layout'
import { cn } from '@/lib/utils'

const route = useRoute()
const layout = useLayoutStore()

const crumbs = computed(() => {
  const trail: string[] = []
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

const currentItem = computed(() => findNavItem(route.path))

function toggleFullscreen() {
  if (document.fullscreenElement) {
    void document.exitFullscreen()
    return
  }
  void document.documentElement.requestFullscreen()
}
</script>

<template>
  <header
    class="bg-background/80 supports-[backdrop-filter]:bg-background/70 flex h-14 shrink-0 items-center gap-3 border-b px-4 backdrop-blur"
  >
    <button
      type="button"
      class="hover:bg-muted focus-visible:ring-ring/40 flex size-8 cursor-pointer items-center justify-center rounded-lg transition-colors outline-none focus-visible:ring-2"
      :aria-label="layout.sidebarCollapsed ? '展开侧边栏' : '收起侧边栏'"
      @click="layout.toggleSidebar()"
    >
      <Menu class="size-[18px]" />
    </button>

    <nav class="flex min-w-0 items-center gap-1.5 text-[13px]" aria-label="面包屑">
      <template v-for="(crumb, index) in crumbs" :key="`${index}-${crumb}`">
        <span v-if="index > 0" class="text-muted-foreground/50" aria-hidden="true">/</span>
        <span
          :class="
            cn(
              'truncate',
              index === crumbs.length - 1
                ? 'text-foreground font-medium'
                : 'text-muted-foreground',
            )
          "
        >
          {{ crumb }}
        </span>
      </template>
      <span v-if="crumbs.length === 0" class="text-muted-foreground truncate">{{ APP_NAME }}</span>
    </nav>

    <div class="ml-auto flex items-center gap-1.5">
      <span
        class="hidden items-center gap-1.5 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-[11px] font-medium text-emerald-700 md:inline-flex dark:border-emerald-500/25 dark:bg-emerald-500/10 dark:text-emerald-300"
        title="后端服务与检索链路正常"
      >
        <span class="relative flex size-1.5">
          <span
            class="absolute inline-flex size-full animate-ping rounded-full bg-emerald-500 opacity-60 motion-reduce:animate-none"
            aria-hidden="true"
          />
          <span class="relative inline-flex size-1.5 rounded-full bg-emerald-500" />
        </span>
        服务正常
      </span>

      <span
        v-if="currentItem?.status === 'online'"
        class="border-primary/25 bg-primary/8 text-primary hidden items-center gap-1 rounded-full border px-2.5 py-1 text-[11px] font-medium sm:inline-flex"
      >
        企业自建
      </span>

      <span class="bg-border mx-1 hidden h-5 w-px sm:block" aria-hidden="true" />

      <button
        type="button"
        class="hover:bg-muted focus-visible:ring-ring/40 flex size-8 cursor-pointer items-center justify-center rounded-lg transition-colors outline-none focus-visible:ring-2"
        aria-label="搜索"
      >
        <Search class="size-4" />
      </button>
      <button
        type="button"
        class="hover:bg-muted focus-visible:ring-ring/40 relative flex size-8 cursor-pointer items-center justify-center rounded-lg transition-colors outline-none focus-visible:ring-2"
        aria-label="通知"
      >
        <Bell class="size-4" />
        <span
          class="bg-destructive ring-background absolute top-1.5 right-1.5 size-1.5 rounded-full ring-2"
          aria-hidden="true"
        />
      </button>
      <button
        type="button"
        class="hover:bg-muted focus-visible:ring-ring/40 hidden size-8 cursor-pointer items-center justify-center rounded-lg transition-colors outline-none focus-visible:ring-2 sm:flex"
        aria-label="全屏"
        @click="toggleFullscreen"
      >
        <Maximize2 class="size-4" />
      </button>
      <UserMenu />
    </div>
  </header>
</template>
