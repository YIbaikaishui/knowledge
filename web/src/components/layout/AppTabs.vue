<script setup lang="ts">
import { ChevronDown, X } from '@lucide/vue'
import { useRoute, useRouter } from 'vue-router'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { PINNED_PATH } from '@/config/nav'
import { useTabsStore } from '@/stores/tabs'
import { cn } from '@/lib/utils'

const route = useRoute()
const router = useRouter()
const tabs = useTabsStore()

function activate(path: string) {
  void router.push(path)
}

function closeTab(path: string) {
  const next = tabs.close(path)
  if (next && route.path === path) {
    void router.push(next)
  }
}

function closeOthers() {
  tabs.closeOthers(route.path)
}

function closeAll() {
  tabs.closeAll()
  if (route.path !== PINNED_PATH) {
    void router.push(PINNED_PATH)
  }
}
</script>

<template>
  <div class="bg-background flex h-10 shrink-0 items-center gap-2 border-b px-3">
    <div
      class="scrollbar-thin flex min-w-0 flex-1 items-center gap-1.5 overflow-x-auto"
      role="tablist"
      aria-label="打开的页面"
    >
      <div
        v-for="tab in tabs.tabs"
        :key="tab.path"
        :class="
          cn(
            'group flex h-7 shrink-0 items-center gap-1 rounded-md border px-2.5 text-xs transition-colors',
            route.path === tab.path
              ? 'border-primary/30 bg-primary/8 text-primary font-medium'
              : 'border-transparent text-muted-foreground hover:bg-muted hover:text-foreground',
          )
        "
      >
        <span
          v-if="route.path === tab.path"
          class="bg-primary size-1.5 rounded-full"
          aria-hidden="true"
        />
        <button type="button" class="cursor-pointer whitespace-nowrap" @click="activate(tab.path)">
          {{ tab.title }}
        </button>
        <button
          v-if="tab.path !== PINNED_PATH"
          type="button"
          class="cursor-pointer rounded-full p-0.5 opacity-0 transition-[opacity,background-color] group-hover:opacity-100 hover:bg-black/10 focus-visible:opacity-100 dark:hover:bg-white/10"
          :aria-label="`关闭 ${tab.title}`"
          @click.stop="closeTab(tab.path)"
        >
          <X class="size-3" />
        </button>
      </div>
    </div>

    <DropdownMenu>
      <DropdownMenuTrigger as-child>
        <Button size="xs" variant="ghost" class="text-muted-foreground shrink-0">
          更多
          <ChevronDown class="size-3" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        <DropdownMenuItem :disabled="route.path === PINNED_PATH" @click="closeTab(route.path)">
          关闭当前
        </DropdownMenuItem>
        <DropdownMenuItem @click="closeOthers">关闭其他</DropdownMenuItem>
        <DropdownMenuItem @click="closeAll">关闭全部</DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  </div>
</template>
