<script setup lang="ts">
import { ChevronLeft, ChevronRight } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { Select } from '@/components/ui/select'
import { cn } from '@/lib/utils'

const page = defineModel<number>('page', { default: 1 })
const pageSize = defineModel<number>('pageSize', { default: 10 })

const props = withDefaults(
  defineProps<{
    total: number
    pageSizes?: number[]
  }>(),
  {
    pageSizes: () => [10, 20, 50, 100],
  },
)

const totalPages = computed(() => Math.max(1, Math.ceil(props.total / pageSize.value)))

/** First page, last page, and a window around the current page; `null` renders an ellipsis. */
const pageItems = computed<(number | null)[]>(() => {
  const last = totalPages.value
  if (last <= 7) {
    return Array.from({ length: last }, (_, index) => index + 1)
  }
  const window = new Set<number>([1, last, page.value])
  for (const offset of [-2, -1, 1, 2]) {
    const candidate = page.value + offset
    if (candidate > 1 && candidate < last) {
      window.add(candidate)
    }
  }
  const sorted = [...window].sort((a, b) => a - b)
  const items: (number | null)[] = []
  let previous = 0
  for (const value of sorted) {
    if (previous && value - previous > 1) {
      items.push(null)
    }
    items.push(value)
    previous = value
  }
  return items
})

const jumpTo = ref('')

function goTo(next: number) {
  page.value = Math.min(Math.max(1, next), totalPages.value)
}

function submitJump() {
  const parsed = Number(jumpTo.value)
  if (Number.isFinite(parsed) && parsed > 0) {
    goTo(Math.trunc(parsed))
  }
  jumpTo.value = ''
}

watch([totalPages, page], ([last, current]) => {
  if (current > last) {
    page.value = last
  }
})
</script>

<template>
  <div class="flex flex-wrap items-center justify-end gap-x-4 gap-y-2 border-t bg-muted/20 px-4 py-2.5 text-sm">
    <span class="text-muted-foreground text-xs">共 <span class="tnum font-medium text-foreground">{{ total }}</span> 条</span>

    <Select v-model="pageSize" class="w-24" trigger-class="h-7 text-xs">
      <option v-for="size in pageSizes" :key="size" :value="size">{{ size }}条/页</option>
    </Select>

    <nav class="flex items-center gap-1" aria-label="分页">
      <button
        type="button"
        class="hover:bg-muted flex size-7 cursor-pointer items-center justify-center rounded-md transition-colors disabled:cursor-not-allowed disabled:opacity-40"
        :disabled="page <= 1"
        aria-label="上一页"
        @click="goTo(page - 1)"
      >
        <ChevronLeft class="size-3.5" />
      </button>

      <template v-for="(item, index) in pageItems" :key="`${item ?? 'gap'}-${index}`">
        <span v-if="item === null" class="text-muted-foreground px-1 text-xs">…</span>
        <button
          v-else
          type="button"
          :aria-current="item === page ? 'page' : undefined"
          :class="
            cn(
              'tnum flex h-7 min-w-7 cursor-pointer items-center justify-center rounded-md px-1.5 text-xs transition-colors',
              item === page
                ? 'bg-primary text-primary-foreground font-medium'
                : 'hover:bg-muted text-foreground',
            )
          "
          @click="goTo(item)"
        >
          {{ item }}
        </button>
      </template>

      <button
        type="button"
        class="hover:bg-muted flex size-7 cursor-pointer items-center justify-center rounded-md transition-colors disabled:cursor-not-allowed disabled:opacity-40"
        :disabled="page >= totalPages"
        aria-label="下一页"
        @click="goTo(page + 1)"
      >
        <ChevronRight class="size-3.5" />
      </button>
    </nav>

    <div class="text-muted-foreground flex items-center gap-1.5">
      <span>前往</span>
      <input
        v-model="jumpTo"
        type="text"
        inputmode="numeric"
        aria-label="前往页码"
        class="border-input focus-visible:border-ring focus-visible:ring-ring/30 h-7 w-12 rounded-md border text-center text-xs outline-none focus-visible:ring-3"
        @keydown.enter.prevent="submitJump"
        @blur="submitJump"
      >
      <span>页</span>
    </div>
  </div>
</template>
