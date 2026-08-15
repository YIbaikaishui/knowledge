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
            'flex h-6.5 shrink-0 items-center gap-1.5 rounded-sm border px-2.5 text-xs transition-colors',
            route.path === tab.path
              ? 'border-primary/40 bg-accent text-primary'
              : 'border-border text-muted-foreground hover:text-foreground bg-background',
          )
        "
      >
        <button type="button" class="cursor-pointer whitespace-nowrap" @click="activate(tab.path)">
          {{ tab.title }}
        </button>
        <button
          v-if="tab.path !== PINNED_PATH"
          type="button"
          class="cursor-pointer rounded-full p-0.5 transition-colors hover:bg-black/10"
          :aria-label="`关闭 ${tab.title}`"
          @click.stop="closeTab(tab.path)"
        >
          <X class="size-3" />
        </button>
      </div>
    </div>

    <DropdownMenu>
      <DropdownMenuTrigger as-child>
        <Button size="xs" class="shrink-0">
          更多
          <ChevronDown class="size-3" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent>
        <DropdownMenuItem :disabled="route.path === PINNED_PATH" @click="closeTab(route.path)">
          关闭当前
        </DropdownMenuItem>
        <DropdownMenuItem @click="closeOthers">关闭其他</DropdownMenuItem>
        <DropdownMenuItem @click="closeAll">关闭全部</DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  </div>
</template>
