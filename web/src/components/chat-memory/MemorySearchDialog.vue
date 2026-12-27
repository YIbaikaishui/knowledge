<script setup lang="ts">
import { Search } from '@lucide/vue'
import { computed } from 'vue'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { MEMORY_LAYERS, memoryLayerMeta } from '@/lib/memory'
import { matchSourceBadge, scoreLabel, scoreTitle } from '@/lib/retrieval'
import type { MemoryHit } from '@/types/memory'
import type { RetrievalMode } from '@/types/wiki'

const open = defineModel<boolean>('open', { default: false })
const queryText = defineModel<string>('queryText', { default: '' })
/** Retrieval strategy shared with the memory page so it survives closing the dialog. */
const retrievalMode = defineModel<RetrievalMode>('retrievalMode', { default: 'hybrid' })
const scopeFilter = defineModel<string>('scopeFilter', { default: '' })
const layerFilter = defineModel<string>('layerFilter', { default: '' })

const props = withDefaults(
  defineProps<{
    scopes?: string[]
    results: MemoryHit[]
    searching: boolean
    error?: string
    /** Trimmed query that produced ``results``; used for the empty state. */
    searchedQuery: string
  }>(),
  {
    scopes: () => [],
    error: '',
  },
)

const emit = defineEmits<{
  search: []
}>()

const retrievalModes: { value: RetrievalMode; label: string; hint: string }[] = [
  { value: 'hybrid', label: '混合', hint: '向量 + 关键词，RRF 融合排序' },
  { value: 'vector', label: '语义', hint: '仅 pgvector 余弦语义召回' },
  { value: 'keyword', label: '关键词', hint: '精确词 / 子串匹配，不调用 embedding' },
]

const retrievalHint = computed(
  () => retrievalModes.find((option) => option.value === retrievalMode.value)?.hint ?? '',
)
const trimmedQuery = computed(() => queryText.value.trim())

const rendered = computed(() =>
  props.results.map((hit) => ({
    hit,
    layer: memoryLayerMeta(hit.layer),
    source: matchSourceBadge(hit.matched_by),
    scoreLabel: scoreLabel(hit),
    scoreTitle: scoreTitle(hit),
  })),
)

function submit() {
  if (!trimmedQuery.value || props.searching) {
    return
  }
  emit('search')
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="flex max-h-[80svh] max-w-2xl flex-col overflow-hidden">
      <DialogHeader>
        <DialogTitle>检索记忆</DialogTitle>
        <DialogDescription>
          在已保存的记忆里按语义与关键词召回，命中卡片展示来源标记与分数；可按 scope 与层级过滤。
        </DialogDescription>
      </DialogHeader>

      <div class="flex shrink-0 flex-wrap items-center gap-2 text-xs">
        <span id="memory-search-mode-label" class="text-muted-foreground">检索模式</span>
        <div
          class="bg-muted inline-flex rounded-md p-0.5"
          role="radiogroup"
          aria-labelledby="memory-search-mode-label"
        >
          <button
            v-for="option in retrievalModes"
            :key="option.value"
            type="button"
            role="radio"
            :aria-checked="retrievalMode === option.value"
            :title="option.hint"
            :class="[
              'cursor-pointer rounded px-2.5 py-1 transition-colors',
              retrievalMode === option.value
                ? 'bg-background text-foreground font-medium shadow-sm'
                : 'text-muted-foreground hover:text-foreground',
            ]"
            @click="retrievalMode = option.value"
          >
            {{ option.label }}
          </button>
        </div>
        <span class="text-muted-foreground">{{ retrievalHint }}</span>
      </div>

      <div class="flex shrink-0 flex-wrap items-center gap-2 text-xs">
        <label for="memory-search-scope" class="text-muted-foreground">Scope</label>
        <Select id="memory-search-scope" v-model="scopeFilter" class="w-40">
          <option value="">全部 scope</option>
          <option v-for="item in scopes" :key="item" :value="item">{{ item }}</option>
        </Select>
        <label for="memory-search-layer" class="text-muted-foreground">层级</label>
        <Select id="memory-search-layer" v-model="layerFilter" class="w-44">
          <option value="">全部层级</option>
          <option v-for="option in MEMORY_LAYERS" :key="option.value" :value="option.value">
            {{ option.optionLabel }}
          </option>
        </Select>
      </div>

      <form class="flex shrink-0 gap-2" @submit.prevent="submit">
        <Input
          v-model="queryText"
          placeholder="输入问题或关键词，例如：发布窗口 / pgvector / ERR_QUOTA_EXCEEDED"
        />
        <Button type="submit" :disabled="searching || !trimmedQuery">
          <Search class="size-4" />
          {{ searching ? '检索中…' : '检索' }}
        </Button>
      </form>

      <p
        v-if="error"
        class="border-destructive/30 bg-destructive/5 text-destructive shrink-0 rounded-md border px-3 py-2 text-xs"
        role="alert"
      >
        {{ error }}
      </p>

      <div class="scrollbar-thin flex min-h-0 flex-1 flex-col gap-2 overflow-y-auto">
        <p v-if="searching" class="text-muted-foreground text-sm">检索中…</p>
        <p v-else-if="rendered.length === 0" class="text-muted-foreground text-sm">
          {{
            searchedQuery
              ? `没有命中「${searchedQuery}」相关记忆，换个说法或调整 scope / 层级后再试。`
              : '输入问题或关键词后点击检索。'
          }}
        </p>
        <article
          v-for="item in rendered"
          :key="item.hit.id"
          class="hover:border-primary/40 rounded-lg border p-3 transition-colors"
          data-testid="memory-search-hit"
        >
          <div class="mb-2 flex flex-wrap items-center gap-2 text-xs">
            <span
              :class="[
                'inline-flex items-center rounded-full border px-2 py-0.5 font-medium',
                item.layer.className,
              ]"
              :title="item.layer.hint"
            >
              {{ item.layer.label }}
            </span>
            <span
              class="bg-primary/10 text-primary inline-flex max-w-full items-center rounded-full px-2 py-0.5 font-medium"
            >
              <span class="truncate">{{ item.hit.scope }}</span>
            </span>
            <span class="min-w-0 truncate font-medium">{{ item.hit.title }}</span>
            <span
              v-if="item.source"
              :class="[
                'inline-flex items-center rounded-full border px-2 py-0.5 font-medium',
                item.source.className,
              ]"
              :title="item.scoreTitle"
              data-testid="memory-hit-source"
            >
              {{ item.source.label }}
            </span>
            <span
              class="bg-muted text-muted-foreground ml-auto rounded-full px-2 py-0.5 font-mono"
              :title="item.scoreTitle"
              data-testid="memory-hit-score"
            >
              {{ item.scoreLabel }}
            </span>
          </div>
          <p class="text-sm leading-relaxed break-words whitespace-pre-wrap">
            {{ item.hit.content }}
          </p>
          <div
            v-if="item.hit.tags.length || item.hit.source_ref"
            class="text-muted-foreground mt-2 flex flex-wrap items-center gap-1.5 text-xs"
          >
            <span
              v-for="tag in item.hit.tags"
              :key="tag"
              class="bg-muted rounded-full px-2 py-0.5"
            >
              #{{ tag }}
            </span>
            <span
              v-if="item.hit.source_ref"
              class="ml-auto truncate font-mono"
              :title="item.hit.source_ref"
            >
              {{ item.hit.source_ref }}
            </span>
          </div>
        </article>
      </div>
    </DialogContent>
  </Dialog>
</template>
