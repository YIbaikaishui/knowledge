<script setup lang="ts">
import type { HTMLAttributes } from 'vue'
import { TabsTrigger } from 'reka-ui'
import { cn } from '@/lib/utils'

const props = defineProps<{
  class?: HTMLAttributes['class']
  value: string
}>()
</script>

<template>
  <TabsTrigger
    data-slot="tabs-trigger"
    :value="value"
    :class="
      cn(
        'data-[state=active]:bg-background data-[state=active]:text-foreground hover:text-foreground data-[state=active]:shadow-sm inline-flex h-[calc(100%-2px)] items-center justify-center rounded-md px-3 py-1 text-sm font-medium whitespace-nowrap transition-all outline-none disabled:pointer-events-none disabled:opacity-50',
        props.class,
      )
    "
  >
    <slot />
  </TabsTrigger>
</template>
