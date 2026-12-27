<script setup lang="ts">
import type { Component } from 'vue'
import { cn } from '@/lib/utils'

export type StatTone = 'primary' | 'emerald' | 'amber' | 'violet' | 'sky' | 'neutral'

export type StatItem = {
  label: string
  value: string | number
  hint?: string
  tone?: StatTone
  icon?: Component
}

withDefaults(
  defineProps<{
    items: StatItem[]
    /** Compact strips use smaller numbers (used inside dialogs). */
    dense?: boolean
  }>(),
  { dense: false },
)

const toneClass: Record<StatTone, string> = {
  primary: 'bg-primary/10 text-primary',
  emerald: 'bg-emerald-500/12 text-emerald-600 dark:text-emerald-400',
  amber: 'bg-amber-500/12 text-amber-600 dark:text-amber-400',
  violet: 'bg-violet-500/12 text-violet-600 dark:text-violet-400',
  sky: 'bg-sky-500/12 text-sky-600 dark:text-sky-400',
  neutral: 'bg-muted text-muted-foreground',
}
</script>

<template>
  <div
    class="grid grid-cols-2 overflow-hidden rounded-xl border bg-card sm:grid-cols-4"
    role="list"
  >
    <div
      v-for="(item, index) in items"
      :key="item.label"
      role="listitem"
      :class="
        cn(
          'relative flex min-w-0 items-center gap-3 px-4',
          dense ? 'py-2.5' : 'py-3.5',
          index > 0 && 'border-l',
          index >= 2 && 'max-sm:border-t',
          index === 2 && 'max-sm:border-l-0',
        )
      "
    >
      <span
        v-if="item.icon"
        :class="[
          'flex shrink-0 items-center justify-center rounded-lg',
          dense ? 'size-7' : 'size-9',
          toneClass[item.tone ?? 'primary'],
        ]"
        aria-hidden="true"
      >
        <component :is="item.icon" :class="dense ? 'size-3.5' : 'size-4'" />
      </span>
      <div class="min-w-0">
        <p class="text-muted-foreground truncate text-[11px] leading-none">{{ item.label }}</p>
        <p
          :class="
            cn(
              'tnum mt-1.5 truncate font-semibold tracking-tight',
              dense ? 'text-sm' : 'text-lg',
            )
          "
        >
          {{ item.value }}
        </p>
        <p v-if="item.hint" class="text-muted-foreground mt-0.5 truncate text-[11px]">
          {{ item.hint }}
        </p>
      </div>
    </div>
  </div>
</template>
