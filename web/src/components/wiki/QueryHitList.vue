<script setup lang="ts">
import { FileText } from '@lucide/vue'
import { computed } from 'vue'
import type { QueryHit } from '@/types/wiki'

const props = withDefaults(
  defineProps<{
    hits: QueryHit[]
    searching: boolean
    /** The query that produced ``hits``; used to highlight matching keywords. */
    query?: string
    searched?: boolean
  }>(),
  {
    query: '',
    searched: false,
  },
)

type Segment = { text: string; match: boolean }
type SourceInfo = { label: string; className: string }

const CJK = /[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]/
const ASCII_WORD = /^[a-z0-9_]+$/
const SEPARATORS = /[\s,，。、;；:：!！?？"'“”‘’()（）[\]【】<>《》]+/

function escapeRegExp(value: string) {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

/**
 * Wrap pure-ASCII keywords in letter/digit boundaries so "in" does not light up
 * inside "computing"; CJK keywords match as plain substrings.
 */
function termPattern(term: string) {
  const escaped = escapeRegExp(term)
  return ASCII_WORD.test(term) ? `(?<![A-Za-z0-9])${escaped}(?![A-Za-z0-9])` : escaped
}

/** Split the query into whitespace/punctuation-delimited keywords plus CJK bigrams. */
function buildTerms(query: string): string[] {
  const terms = new Set<string>()
  for (const token of query.trim().split(SEPARATORS)) {
    if (!token) {
      continue
    }
    const lowered = token.toLowerCase()
    if (lowered.length >= 2 || CJK.test(token)) {
      terms.add(lowered)
    }
    if (CJK.test(token)) {
      for (let index = 0; index < token.length - 1; index += 1) {
        terms.add(token.slice(index, index + 2).toLowerCase())
      }
    }
  }
  return [...terms].sort((left, right) => right.length - left.length)
}

function highlight(content: string, query: string): Segment[] {
  const terms = buildTerms(query)
  if (terms.length === 0) {
    return [{ text: content, match: false }]
  }
  const pattern = new RegExp(`(${terms.map(termPattern).join('|')})`, 'gi')
  return content
    .split(pattern)
    .filter((part) => part !== '')
    .map((part) => ({ text: part, match: terms.includes(part.toLowerCase()) }))
}

/** Badge describing which retrieval path(s) recalled the hit. */
function sourceInfo(hit: QueryHit): SourceInfo | null {
  const sources = hit.matched_by ?? []
  const hasVector = sources.includes('vector')
  const hasKeyword = sources.includes('keyword')
  if (hasVector && hasKeyword) {
    return {
      label: '向量+关键词',
      className:
        'border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-300',
    }
  }
  if (hasVector) {
    return {
      label: '向量',
      className:
        'border-sky-200 bg-sky-50 text-sky-700 dark:border-sky-500/30 dark:bg-sky-500/10 dark:text-sky-300',
    }
  }
  if (hasKeyword) {
    return {
      label: '关键词',
      className:
        'border-violet-200 bg-violet-50 text-violet-700 dark:border-violet-500/30 dark:bg-violet-500/10 dark:text-violet-300',
    }
  }
  return null
}

function formatScore(score: number) {
  return Number.isFinite(score) ? score.toFixed(3) : '—'
}

/** Human-readable score: RRF for hybrid, keyword score for lexical-only, cosine otherwise. */
function scoreLabel(hit: QueryHit): string {
  if (!Number.isFinite(hit.score)) {
    return '—'
  }
  if (hit.rrf_score != null) {
    return `RRF ${hit.score.toFixed(4)}`
  }
  if (hit.matched_by?.includes('keyword') && !hit.matched_by?.includes('vector')) {
    return `关键词 ${formatScore(hit.score)}`
  }
  return `余弦 ${formatScore(hit.score)}`
}

/** Tooltip explaining the ranks and raw scores behind the final score. */
function scoreTitle(hit: QueryHit): string {
  const parts: string[] = []
  if (hit.vector_rank != null) {
    const detail = hit.vector_score != null ? `（余弦 ${formatScore(hit.vector_score)}）` : ''
    parts.push(`向量路第 ${hit.vector_rank} 名${detail}`)
  }
  if (hit.keyword_rank != null) {
    const detail = hit.keyword_score != null ? `（关键词分 ${formatScore(hit.keyword_score)}）` : ''
    parts.push(`关键词路第 ${hit.keyword_rank} 名${detail}`)
  }
  if (hit.rrf_score != null) {
    parts.push(`RRF(k=60) = ${hit.rrf_score.toFixed(5)}`)
  }
  return parts.join(' · ')
}

const rendered = computed(() =>
  props.hits.map((hit) => ({
    hit,
    segments: highlight(hit.content, props.query),
    source: sourceInfo(hit),
    scoreLabel: scoreLabel(hit),
    scoreTitle: scoreTitle(hit),
  })),
)
</script>

<template>
  <div class="scrollbar-thin flex min-h-0 flex-1 flex-col gap-2 overflow-y-auto">
    <p v-if="searching" class="text-muted-foreground text-sm">检索中…</p>
    <p v-else-if="rendered.length === 0" class="text-muted-foreground text-sm">
      {{
        searched && query
          ? `没有命中「${query}」相关内容，换个说法或补充文档后再试。`
          : '尚无结果。输入问题后点击检索。'
      }}
    </p>
    <article
      v-for="item in rendered"
      :key="item.hit.chunk_id"
      class="hover:border-primary/40 rounded-lg border p-3 transition-colors"
    >
      <div class="mb-2 flex flex-wrap items-center gap-2 text-xs">
        <span
          class="bg-primary/10 text-primary inline-flex max-w-full items-center gap-1 rounded-full px-2 py-0.5 font-medium"
          :title="item.hit.document_title"
        >
          <FileText class="size-3 shrink-0" />
          <span class="truncate">{{ item.hit.document_title }}</span>
        </span>
        <span class="text-muted-foreground">切片 #{{ item.hit.ordinal + 1 }}</span>
        <span
          v-if="item.source"
          :class="[
            'inline-flex items-center rounded-full border px-2 py-0.5 font-medium',
            item.source.className,
          ]"
          :title="item.scoreTitle"
          data-testid="hit-source"
        >
          {{ item.source.label }}
        </span>
        <span
          class="bg-muted text-muted-foreground ml-auto rounded-full px-2 py-0.5 font-mono"
          :title="item.scoreTitle"
          data-testid="hit-score"
        >
          {{ item.scoreLabel }}
        </span>
      </div>
      <p class="text-sm leading-relaxed break-words whitespace-pre-wrap">
        <template v-for="(segment, index) in item.segments" :key="index">
          <mark
            v-if="segment.match"
            class="text-foreground rounded-xs bg-amber-200/70 px-0.5 dark:bg-amber-400/30"
            >{{ segment.text }}</mark
          ><template v-else>{{ segment.text }}</template>
        </template>
      </p>
    </article>
  </div>
</template>
