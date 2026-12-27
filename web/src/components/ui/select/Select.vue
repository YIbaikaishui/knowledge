<script setup lang="ts">
import { ChevronDown } from '@lucide/vue'
import type { HTMLAttributes } from 'vue'
import { cn } from '@/lib/utils'

const model = defineModel<string | number | null>()

const props = defineProps<{
  class?: HTMLAttributes['class']
  triggerClass?: HTMLAttributes['class']
  id?: string
  disabled?: boolean
}>()
</script>

<template>
  <div :class="cn('relative', props.class)">
    <select
      :id="id"
      v-model="model"
      :disabled="disabled"
      :class="
        cn(
          'border-input bg-background hover:border-input/80 focus-visible:border-ring focus-visible:ring-ring/30 h-8 w-full cursor-pointer appearance-none rounded-md border py-1 pr-7 pl-2.5 text-sm outline-none transition-[color,box-shadow] focus-visible:ring-3 disabled:cursor-not-allowed disabled:opacity-50',
          props.triggerClass,
        )
      "
    >
      <slot />
    </select>
    <ChevronDown
      class="text-muted-foreground pointer-events-none absolute top-1/2 right-2 size-3.5 -translate-y-1/2"
    />
  </div>
</template>
