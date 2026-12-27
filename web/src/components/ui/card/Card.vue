<script setup lang="ts">
import type { HTMLAttributes } from 'vue'
import { cn } from '@/lib/utils'

const props = defineProps<{
  class?: HTMLAttributes['class']
}>()
</script>

<template>
  <div
    data-slot="card"
    :class="
      cn(
        'bg-card text-card-foreground rounded-xl border shadow-[0_1px_2px_rgba(16,26,48,0.04)]',
        props.class,
      )
    "
  >
    <slot />
  </div>
</template>
