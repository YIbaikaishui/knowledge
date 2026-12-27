<script setup lang="ts" generic="T extends Record<string, any>">
import { ChevronDown, ChevronRight, ChevronUp, Columns3, RefreshCw, Search, SlidersHorizontal } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import ProPagination from '@/components/pro-table/ProPagination.vue'
import ProSearchForm from '@/components/pro-table/ProSearchForm.vue'
import type { ProColumn, ProSort } from '@/components/pro-table/types'
import { Card } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { cn } from '@/lib/utils'

const selected = defineModel<(string | number)[]>('selected', { default: () => [] })

const props = withDefaults(
  defineProps<{
    columns: ProColumn[]
    rows: T[]
    rowKey: (row: T) => string | number
    loading?: boolean
    selectable?: boolean
    expandable?: boolean
    emptyText?: string
  }>(),
  {
    loading: false,
    selectable: false,
    expandable: false,
    emptyText: '暂无数据',
  },
)

const emit = defineEmits<{
  search: []
  reset: []
  refresh: []
}>()

const slots = defineSlots<{
  search?: () => unknown
  toolbar?: () => unknown
  expand?: (props: { row: T }) => unknown
  [key: `cell-${string}`]: (props: { row: T; index: number }) => unknown
}>()

const page = ref(1)
const pageSize = ref(10)
const sort = ref<ProSort | null>(null)
const hiddenKeys = ref<string[]>([])
const expandedKeys = ref<(string | number)[]>([])
const searchVisible = ref(true)
const searchExpanded = ref(true)
const compact = ref(false)

const visibleColumns = computed(() =>
  props.columns.filter((column) => !hiddenKeys.value.includes(column.key)),
)

const sortedRows = computed(() => {
  const current = sort.value
  if (!current) {
    return props.rows
  }
  const factor = current.order === 'asc' ? 1 : -1
  return [...props.rows].sort((a, b) => {
    const left = a[current.key]
    const right = b[current.key]
    if (typeof left === 'number' && typeof right === 'number') {
      return (left - right) * factor
    }
    return String(left ?? '').localeCompare(String(right ?? ''), 'zh-CN') * factor
  })
})

const pagedRows = computed(() => {
  const start = (page.value - 1) * pageSize.value
  return sortedRows.value.slice(start, start + pageSize.value)
})

const pageKeys = computed(() => pagedRows.value.map((row) => props.rowKey(row)))

const allSelected = computed(
  () => pageKeys.value.length > 0 && pageKeys.value.every((key) => selected.value.includes(key)),
)

const someSelected = computed(
  () => !allSelected.value && pageKeys.value.some((key) => selected.value.includes(key)),
)

const columnSpan = computed(
  () => visibleColumns.value.length + 1 + (props.selectable ? 1 : 0) + (props.expandable ? 1 : 0),
)

/** Snap back into range when filtering shrinks the dataset. */
watch(
  () => props.rows,
  () => {
    page.value = 1
  },
)

function alignClass(column: ProColumn) {
  if (column.align === 'center') {
    return 'text-center'
  }
  if (column.align === 'right') {
    return 'text-right'
  }
  return 'text-left'
}

function toggleSort(key: string) {
  const current = sort.value
  if (!current || current.key !== key) {
    sort.value = { key, order: 'asc' }
    return
  }
  sort.value = current.order === 'asc' ? { key, order: 'desc' } : null
}

function toggleAll() {
  if (allSelected.value) {
    selected.value = selected.value.filter((key) => !pageKeys.value.includes(key))
    return
  }
  selected.value = [...new Set([...selected.value, ...pageKeys.value])]
}

function toggleRow(key: string | number) {
  selected.value = selected.value.includes(key)
    ? selected.value.filter((item) => item !== key)
    : [...selected.value, key]
}

function toggleExpand(key: string | number) {
  expandedKeys.value = expandedKeys.value.includes(key)
    ? expandedKeys.value.filter((item) => item !== key)
    : [...expandedKeys.value, key]
}

function toggleColumn(key: string) {
  hiddenKeys.value = hiddenKeys.value.includes(key)
    ? hiddenKeys.value.filter((item) => item !== key)
    : [...hiddenKeys.value, key]
}
</script>

<template>
  <div class="flex h-full min-h-0 flex-col gap-3">
    <ProSearchForm
      v-if="slots.search && searchVisible"
      v-model:expanded="searchExpanded"
      :searching="loading"
      @search="emit('search')"
      @reset="emit('reset')"
    >
      <slot name="search" />
    </ProSearchForm>

    <Card class="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden">
      <div class="flex shrink-0 flex-wrap items-center gap-2 border-b px-4 py-2.5">
        <slot name="toolbar" />
        <div class="ml-auto flex items-center gap-1">
          <button
            type="button"
            class="hover:bg-muted focus-visible:ring-ring/40 flex size-7.5 cursor-pointer items-center justify-center rounded-lg transition-colors outline-none focus-visible:ring-2"
            aria-label="刷新"
            title="刷新"
            @click="emit('refresh')"
          >
            <RefreshCw :class="cn('size-3.5', loading && 'animate-spin')" />
          </button>

          <DropdownMenu>
            <DropdownMenuTrigger as-child>
              <button
                type="button"
                class="hover:bg-muted focus-visible:ring-ring/40 flex size-7.5 cursor-pointer items-center justify-center rounded-lg transition-colors outline-none focus-visible:ring-2"
                aria-label="列设置"
                title="列设置"
              >
                <Columns3 class="size-3.5" />
              </button>
            </DropdownMenuTrigger>
            <DropdownMenuContent class="p-2">
              <p class="text-muted-foreground px-1.5 pt-0.5 pb-1.5 text-[11px] font-medium tracking-wide">显示列</p>
              <label
                v-for="column in columns"
                :key="column.key"
                class="hover:bg-muted flex cursor-pointer items-center gap-2 rounded-sm px-1 py-1 text-sm"
              >
                <Checkbox
                  :model-value="!hiddenKeys.includes(column.key)"
                  :disabled="column.hideable === false"
                  @update:model-value="toggleColumn(column.key)"
                />
                {{ column.title }}
              </label>
            </DropdownMenuContent>
          </DropdownMenu>

          <button
            type="button"
            class="hover:bg-muted focus-visible:ring-ring/40 flex size-7.5 cursor-pointer items-center justify-center rounded-lg transition-colors outline-none focus-visible:ring-2"
            :aria-pressed="compact"
            aria-label="行密度"
            title="行密度"
            @click="compact = !compact"
          >
            <SlidersHorizontal class="size-3.5" />
          </button>

          <button
            v-if="slots.search"
            type="button"
            :class="
              cn(
                'flex size-7.5 cursor-pointer items-center justify-center rounded-lg transition-colors outline-none focus-visible:ring-2',
                searchVisible ? 'text-primary bg-accent' : 'hover:bg-muted',
              )
            "
            :aria-pressed="searchVisible"
            aria-label="显示搜索栏"
            title="显示搜索栏"
            @click="searchVisible = !searchVisible"
          >
            <Search class="size-3.5" />
          </button>
        </div>
      </div>

      <div class="scrollbar-thin min-h-0 flex-1 overflow-auto border-t">
        <table class="w-full border-collapse text-sm">
          <thead class="bg-table-head sticky top-0 z-10 [&_th]:text-[12px] [&_th]:font-medium [&_th]:text-muted-foreground">
            <tr>
              <th v-if="selectable" class="w-10 border-b px-3 py-2.5">
                <Checkbox
                  :model-value="allSelected"
                  :indeterminate="someSelected"
                  label="全选本页"
                  @update:model-value="toggleAll"
                />
              </th>
              <th class="w-12 border-b px-3 py-2.5 text-center font-medium">#</th>
              <th v-if="expandable" class="w-16 border-b px-3 py-2.5 text-center font-medium">
                展开
              </th>
              <th
                v-for="column in visibleColumns"
                :key="column.key"
                :style="column.width ? { width: column.width } : undefined"
                :class="
                  cn(
                    'border-b px-3 py-2.5 font-medium whitespace-nowrap',
                    alignClass(column),
                    column.sortable && 'cursor-pointer select-none',
                    sort?.key === column.key && 'bg-accent text-accent-foreground',
                  )
                "
                @click="column.sortable ? toggleSort(column.key) : undefined"
              >
                <span class="inline-flex items-center gap-1">
                  {{ column.title }}
                  <span v-if="column.sortable" class="flex flex-col">
                    <ChevronUp
                      :class="
                        cn(
                          'size-2.5',
                          sort?.key === column.key && sort.order === 'asc'
                            ? 'text-primary'
                            : 'text-muted-foreground/50',
                        )
                      "
                    />
                    <ChevronDown
                      :class="
                        cn(
                          '-mt-0.5 size-2.5',
                          sort?.key === column.key && sort.order === 'desc'
                            ? 'text-primary'
                            : 'text-muted-foreground/50',
                        )
                      "
                    />
                  </span>
                </span>
              </th>
            </tr>
          </thead>

          <tbody>
            <tr v-if="loading">
              <td :colspan="columnSpan" class="text-muted-foreground px-3 py-14 text-center text-sm">
                加载中…
              </td>
            </tr>
            <tr v-else-if="pagedRows.length === 0">
              <td :colspan="columnSpan" class="text-muted-foreground px-3 py-14 text-center text-sm">
                {{ emptyText }}
              </td>
            </tr>

            <template v-for="(row, rowIndex) in pagedRows" v-else :key="rowKey(row)">
              <tr class="hover:bg-primary/[0.035] transition-colors">
                <td :class="cn('border-b px-3', compact ? 'py-1.5' : 'py-2.5')">
                  <Checkbox
                    v-if="selectable"
                    :model-value="selected.includes(rowKey(row))"
                    label="选择该行"
                    @update:model-value="toggleRow(rowKey(row))"
                  />
                </td>
                <td
                  :class="
                    cn(
                      'text-muted-foreground border-b px-3 text-center',
                      compact ? 'py-1.5' : 'py-2.5',
                    )
                  "
                >
                  {{ (page - 1) * pageSize + rowIndex + 1 }}
                </td>
                <td
                  v-if="expandable"
                  :class="cn('border-b px-3 text-center', compact ? 'py-1.5' : 'py-2.5')"
                >
                  <button
                    type="button"
                    class="hover:bg-muted inline-flex size-6 cursor-pointer items-center justify-center rounded-sm transition-colors"
                    :aria-expanded="expandedKeys.includes(rowKey(row))"
                    aria-label="展开该行"
                    @click="toggleExpand(rowKey(row))"
                  >
                    <ChevronRight
                      :class="
                        cn(
                          'size-3.5 transition-transform',
                          expandedKeys.includes(rowKey(row)) && 'rotate-90',
                        )
                      "
                    />
                  </button>
                </td>
                <td
                  v-for="column in visibleColumns"
                  :key="column.key"
                  :class="
                    cn(
                      'border-b px-3',
                      compact ? 'py-1.5' : 'py-2.5',
                      alignClass(column),
                      column.primary && 'text-primary',
                    )
                  "
                >
                  <slot :name="`cell-${column.key}`" :row="row" :index="rowIndex">
                    {{ row[column.key] }}
                  </slot>
                </td>
              </tr>
              <tr v-if="expandable && expandedKeys.includes(rowKey(row))" class="bg-muted/30">
                <td :colspan="columnSpan" class="border-b px-4 py-3">
                  <slot name="expand" :row="row" />
                </td>
              </tr>
            </template>
          </tbody>
        </table>
      </div>

      <ProPagination
        v-model:page="page"
        v-model:page-size="pageSize"
        class="shrink-0 border-t"
        :total="rows.length"
      />
    </Card>
  </div>
</template>
