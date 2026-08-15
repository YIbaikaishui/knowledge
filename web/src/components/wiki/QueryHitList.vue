<script setup lang="ts">
import type { QueryHit } from '@/types/wiki'

defineProps<{
  hits: QueryHit[]
  searching: boolean
}>()

function formatScore(score: number) {
  return score.toFixed(3)
}
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col gap-2 overflow-y-auto">
    <p v-if="searching" class="text-muted-foreground text-sm">检索中…</p>
    <p v-else-if="hits.length === 0" class="text-muted-foreground text-sm">尚无结果。输入问题后点击检索。</p>
    <article
      v-for="hit in hits"
      :key="hit.chunk_id"
      class="rounded-lg border p-3"
    >
      <p class="text-muted-foreground mb-1 text-xs">
        {{ hit.document_title }} · chunk {{ hit.ordinal }} · 分数 {{ formatScore(hit.score) }}
      </p>
      <p class="text-sm leading-relaxed whitespace-pre-wrap">{{ hit.content }}</p>
    </article>
  </div>
</template>
