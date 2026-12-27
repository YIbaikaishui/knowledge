<script setup lang="ts">
import { Hourglass, Rocket } from '@lucide/vue'
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { findNavGroup, onlineNavItems } from '@/config/nav'
import { cn } from '@/lib/utils'

const route = useRoute()
const title = computed(() =>
  typeof route.meta.title === 'string' ? route.meta.title : '即将上线',
)
const group = computed(() => findNavGroup(route.path))

/** The other shipped pages, offered as a way out of the placeholder. */
const shipped = computed(() =>
  onlineNavItems.filter((entry) => entry.path !== route.path).slice(0, 3),
)
</script>

<template>
  <div class="flex h-full min-h-0 items-center justify-center">
    <div
      class="bg-card relative w-full max-w-xl overflow-hidden rounded-2xl border p-8 text-center shadow-sm"
    >
      <div
        class="from-primary/12 pointer-events-none absolute inset-x-0 top-0 h-32 bg-gradient-to-b to-transparent"
        aria-hidden="true"
      />
      <div class="relative">
        <span
          class="border-primary/20 bg-background text-primary mx-auto flex size-14 items-center justify-center rounded-2xl border shadow-sm"
          aria-hidden="true"
        >
          <Hourglass class="size-6" />
        </span>
        <div
          class="text-muted-foreground mt-4 inline-flex items-center gap-1.5 rounded-full bg-muted px-2.5 py-1 text-[11px] font-medium"
        >
          {{ group?.title ?? '产品规划' }} · 规划中
        </div>
        <h1 class="mt-3 text-xl font-semibold tracking-tight">{{ title }}</h1>
        <p class="text-muted-foreground mx-auto mt-2 max-w-sm text-sm leading-relaxed">
          该能力已列入路线图，当前版本尚未接入。已上线的 Wiki 知识库、Chat_Memory 与 API Key
          可直接使用。
        </p>

        <div class="mt-6 grid gap-2 sm:grid-cols-3">
          <RouterLink
            v-for="entry in shipped"
            :key="entry.path"
            :to="entry.path"
            :class="
              cn(
                'hover:border-primary/40 hover:bg-primary/5 group flex flex-col items-start gap-1 rounded-xl border p-3 text-left transition-colors',
              )
            "
          >
            <span class="text-primary flex items-center gap-1.5 text-xs font-medium">
              <Rocket class="size-3.5" />
              {{ entry.title }}
            </span>
            <span class="text-muted-foreground text-[11px]">{{ entry.caption ?? '已上线' }}</span>
          </RouterLink>
        </div>
      </div>
    </div>
  </div>
</template>
