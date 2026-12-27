<script setup lang="ts">
import { ChevronDown, RefreshCw, Search, SlidersHorizontal } from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { cn } from '@/lib/utils'

const expanded = defineModel<boolean>('expanded', { default: true })

defineProps<{
  searching?: boolean
}>()

const emit = defineEmits<{
  search: []
  reset: []
}>()
</script>

<template>
  <Card class="shrink-0 px-4 py-3">
    <form class="flex items-start gap-4" @submit.prevent="emit('search')">
      <div class="flex shrink-0 items-center gap-1.5 pt-0.5">
        <span
          class="bg-primary/8 text-primary flex size-7 items-center justify-center rounded-lg"
          aria-hidden="true"
        >
          <SlidersHorizontal class="size-3.5" />
        </span>
        <span class="text-muted-foreground hidden text-xs font-medium sm:block">筛选</span>
      </div>

      <div
        :class="
          cn(
            'grid min-w-0 flex-1 gap-x-6 gap-y-3 sm:grid-cols-2 xl:grid-cols-3',
            expanded ? '' : 'max-h-8 overflow-hidden',
          )
        "
      >
        <slot />
      </div>

      <div class="flex shrink-0 items-center gap-2">
        <Button type="submit" size="sm" :disabled="searching">
          <Search class="size-3.5" />
          搜索
        </Button>
        <Button type="button" size="sm" variant="outline" @click="emit('reset')">
          <RefreshCw class="size-3.5" />
          重置
        </Button>
        <Button
          type="button"
          size="sm"
          variant="ghost"
          class="text-muted-foreground"
          @click="expanded = !expanded"
        >
          {{ expanded ? '收起' : '展开' }}
          <ChevronDown :class="cn('size-3.5 transition-transform', expanded && 'rotate-180')" />
        </Button>
      </div>
    </form>
  </Card>
</template>
