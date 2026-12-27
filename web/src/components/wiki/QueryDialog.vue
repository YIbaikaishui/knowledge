<script setup lang="ts">
import { ExternalLink, FileText, Search, Sparkles } from '@lucide/vue'
import { computed, ref } from 'vue'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import QueryHitList from '@/components/wiki/QueryHitList.vue'
import type { AskCitation, AskResult, HealthRead, QueryHit, RetrievalMode } from '@/types/wiki'

const open = defineModel<boolean>('open', { default: false })
const queryText = defineModel<string>('queryText', { default: '' })
/** Retrieval strategy shared with the wiki page so it survives closing the dialog. */
const retrievalMode = defineModel<RetrievalMode>('retrievalMode', { default: 'hybrid' })

const props = defineProps<{
  hits: QueryHit[]
  searching: boolean
  libraryName: string
  health: HealthRead | null
  /** Trimmed query that produced ``hits``; used for highlight and empty state. */
  matchedQuery: string
  asking: boolean
  askResult: AskResult | null
  askError: string
  /** Trimmed query that produced ``askResult``; used for highlight in retrieval-only mode. */
  askQuery: string
}>()

const emit = defineEmits<{
  search: []
  ask: []
  'open-citation': [citation: AskCitation]
}>()

/** 'retrieval' = ranked chunks only; 'ask' = optional LLM answer grounded in those chunks. */
const mode = ref<string>('retrieval')

const retrievalModes: { value: RetrievalMode; label: string; hint: string }[] = [
  { value: 'hybrid', label: '混合', hint: '向量 + 关键词，RRF 融合排序' },
  { value: 'vector', label: '语义', hint: '仅 pgvector 余弦语义召回' },
  { value: 'keyword', label: '关键词', hint: '精确词 / 子串匹配，不调用 embedding' },
]

const retrievalHint = computed(
  () => retrievalModes.find((option) => option.value === retrievalMode.value)?.hint ?? '',
)

const trimmedQuery = computed(() => queryText.value.trim())
const busy = computed(() => props.searching || props.asking)

function submit() {
  if (!trimmedQuery.value || busy.value) {
    return
  }
  if (mode.value === 'ask') {
    emit('ask')
  } else {
    emit('search')
  }
}

function formatScore(score: number) {
  return Number.isFinite(score) ? score.toFixed(3) : '—'
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="flex max-h-[80svh] max-w-2xl flex-col overflow-hidden">
      <DialogHeader class="pr-8">
        <DialogTitle class="flex items-center gap-2">
          <span
            class="bg-primary/10 text-primary flex size-7 items-center justify-center rounded-lg"
            aria-hidden="true"
          >
            <Search class="size-4" />
          </span>
          检索知识库
        </DialogTitle>
        <DialogDescription>
          在「{{ libraryName }}」内召回相关切片，或让 AI 仅基于这些切片生成带引用的回答。
        </DialogDescription>
      </DialogHeader>
      <p
        v-if="health"
        :class="[
          'rounded-md border px-3 py-2 text-xs',
          health.embedding_provider === 'hash'
            ? 'border-amber-300/60 bg-amber-50 text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-300'
            : 'border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-300',
        ]"
        role="status"
      >
        <template v-if="health.embedding_provider === 'hash'">
          演示模式：仅原文命中，配置真实 embedding 后生效
        </template>
        <template v-else>
          语义检索模式：{{ health.embedding_model }}（{{ health.embedding_dimension }} 维）
        </template>
      </p>
      <p
        v-if="health && !health.llm_configured"
        class="rounded-md border border-amber-300/60 bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-300"
        role="status"
      >
        纯检索模式：未配置 LLM（LLM_API_KEY），「AI 问答」只返回检索片段，不生成回答
      </p>
      <p
        v-else-if="health?.llm_configured"
        class="rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-300"
        role="status"
      >
        AI 问答已启用：{{ health.llm_model ?? '已配置模型' }}，仅基于检索片段作答并标注引用编号
      </p>

      <Tabs v-model="mode" class="flex min-h-0 flex-1 flex-col gap-2">
        <TabsList class="shrink-0">
          <TabsTrigger value="retrieval">片段检索</TabsTrigger>
          <TabsTrigger value="ask">AI 问答</TabsTrigger>
        </TabsList>
        <div class="flex shrink-0 flex-wrap items-center gap-2 text-xs">
          <span id="retrieval-mode-label" class="text-muted-foreground">检索模式</span>
          <div
            class="bg-muted inline-flex rounded-lg p-0.5"
            role="radiogroup"
            aria-labelledby="retrieval-mode-label"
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
        <form class="flex shrink-0 gap-2" @submit.prevent="submit">
          <Input
            v-model="queryText"
            :placeholder="
              mode === 'ask'
                ? '输入问题，基于知识库片段生成带引用的回答'
                : '输入问题，返回相关切片'
            "
          />
          <Button type="submit" :disabled="busy || !trimmedQuery">
            <Sparkles v-if="mode === 'ask'" class="size-4" />
            <Search v-else class="size-4" />
            <template v-if="mode === 'ask'">{{ asking ? '生成中…' : 'AI 问答' }}</template>
            <template v-else>{{ searching ? '检索中…' : '检索' }}</template>
          </Button>
        </form>

        <TabsContent value="retrieval" class="flex min-h-0 flex-1 flex-col">
          <QueryHitList
            :hits="hits"
            :searching="searching"
            :query="matchedQuery"
            :searched="Boolean(matchedQuery)"
          />
        </TabsContent>

        <TabsContent value="ask" class="flex min-h-0 flex-1 flex-col">
          <p v-if="asking" class="text-muted-foreground text-sm">正在检索片段并生成回答…</p>
          <p
            v-else-if="askError"
            class="border-destructive/30 bg-destructive/5 text-destructive rounded-md border px-3 py-2 text-xs"
            role="alert"
          >
            {{ askError }}
          </p>
          <p v-else-if="!askResult" class="text-muted-foreground text-sm">
            输入问题后点击「AI 问答」，系统会先检索相关片段，再生成带引用编号的回答。
          </p>
          <div v-else class="flex min-h-0 flex-1 flex-col gap-2">
            <template v-if="askResult.mode === 'llm' && askResult.answer">
              <div class="scrollbar-thin flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto pr-1">
                <section class="bg-primary/[0.03] border-primary/20 rounded-xl border p-3.5" aria-label="AI 回答">
                  <div class="text-primary mb-2 flex items-center gap-1.5 text-xs font-medium">
                    <Sparkles class="size-3.5" />
                    AI 回答
                  </div>
                  <div class="text-sm leading-relaxed break-words whitespace-pre-wrap">
                    {{ askResult.answer }}
                  </div>
                </section>
                <section
                  v-if="askResult.citations.length"
                  class="flex flex-col gap-2"
                  aria-label="引用来源"
                >
                  <p class="text-muted-foreground text-xs">引用来源（点击查看对应分块）</p>
                  <div class="grid gap-2 sm:grid-cols-2">
                    <button
                      v-for="citation in askResult.citations"
                      :key="citation.ref"
                      type="button"
                      class="hover:border-primary/50 hover:bg-primary/5 focus-visible:ring-ring/40 group flex cursor-pointer items-start gap-2 rounded-xl border p-2.5 text-left transition-colors outline-none focus-visible:ring-2"
                      :title="`查看《${citation.title}》分块 #${citation.chunk_index + 1}`"
                      @click="emit('open-citation', citation)"
                    >
                      <span
                        class="bg-primary/10 text-primary mt-0.5 inline-flex size-6 shrink-0 items-center justify-center rounded-full font-mono text-xs font-semibold"
                      >
                        [{{ citation.ref }}]
                      </span>
                      <span class="min-w-0 flex-1">
                        <span class="flex items-center gap-1 text-sm font-medium">
                          <FileText class="text-muted-foreground size-3.5 shrink-0" />
                          <span class="truncate">{{ citation.title }}</span>
                        </span>
                        <span
                          class="text-muted-foreground mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs"
                        >
                          <span>分块 #{{ citation.chunk_index + 1 }}</span>
                          <span class="font-mono">分数 {{ formatScore(citation.score) }}</span>
                        </span>
                      </span>
                      <ExternalLink
                        class="text-muted-foreground group-hover:text-primary mt-0.5 size-3.5 shrink-0"
                      />
                    </button>
                  </div>
                </section>
              </div>
            </template>
            <template v-else>
              <p
                class="shrink-0 rounded-md border border-amber-300/60 bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-300"
                role="status"
              >
                {{ askResult.notice ?? '当前为纯检索模式，仅返回检索片段。' }}
              </p>
              <QueryHitList
                v-if="askResult.hits.length"
                :hits="askResult.hits"
                :searching="false"
                :query="askQuery"
                :searched="Boolean(askQuery)"
              />
            </template>
          </div>
        </TabsContent>
      </Tabs>
    </DialogContent>
  </Dialog>
</template>
