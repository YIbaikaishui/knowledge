<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { Activity, Cpu, Database, Sparkles } from '@lucide/vue'
import { fetchHealth } from '@/api/health'
import type { HealthRead } from '@/types/wiki'

/** Read-only capability strip shared by the console pages; never blocks on failure. */
const health = ref<HealthRead | null>(null)

const embeddingLabel = computed(() => {
  const value = health.value
  if (!value) {
    return '检测中…'
  }
  return value.embedding_provider === 'hash' ? 'Hash 演示' : value.embedding_model
})

const embeddingTone = computed(() =>
  health.value && health.value.embedding_provider !== 'hash'
    ? 'border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-500/25 dark:bg-emerald-500/10 dark:text-emerald-300'
    : 'border-amber-200 bg-amber-50 text-amber-700 dark:border-amber-500/25 dark:bg-amber-500/10 dark:text-amber-300',
)

const llmLabel = computed(() => {
  const value = health.value
  if (!value) {
    return '检测中…'
  }
  return value.llm_configured ? (value.llm_model ?? '已配置') : '纯检索模式'
})

const llmTone = computed(() =>
  health.value?.llm_configured
    ? 'border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-500/25 dark:bg-emerald-500/10 dark:text-emerald-300'
    : 'border-border bg-muted text-muted-foreground',
)

onMounted(async () => {
  try {
    const { data } = await fetchHealth()
    health.value = data
  } catch {
    health.value = null
  }
})
</script>

<template>
  <div class="text-muted-foreground flex flex-wrap items-center gap-x-4 gap-y-2 text-[11px]">
    <span class="inline-flex items-center gap-1.5">
      <Activity class="text-emerald-500 size-3.5" />
      API 正常
    </span>
    <span class="border-border/70 inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5">
      <Database class="size-3" />
      <span :class="embeddingTone" class="rounded px-0">{{ embeddingLabel }}</span>
      <span class="tnum">{{ health?.embedding_dimension ?? '—' }}d</span>
    </span>
    <span class="border-border/70 inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5">
      <Cpu class="size-3" />
      <span :class="llmTone" class="rounded px-0">{{ llmLabel }}</span>
    </span>
    <span class="inline-flex items-center gap-1.5">
      <Sparkles class="text-primary size-3.5" />
      混合检索 · RRF(k=60)
    </span>
  </div>
</template>
