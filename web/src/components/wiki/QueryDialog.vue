<script setup lang="ts">
import { Search } from '@lucide/vue'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import QueryHitList from '@/components/wiki/QueryHitList.vue'
import type { HealthRead, QueryHit } from '@/types/wiki'

const open = defineModel<boolean>('open', { default: false })
const queryText = defineModel<string>('queryText', { default: '' })

defineProps<{
  hits: QueryHit[]
  searching: boolean
  libraryName: string
  health: HealthRead | null
  /** Trimmed query that produced ``hits``; used for highlight and empty state. */
  matchedQuery: string
}>()

const emit = defineEmits<{
  search: []
}>()
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="flex max-h-[80svh] max-w-2xl flex-col">
      <DialogHeader>
        <DialogTitle>检索知识库</DialogTitle>
        <DialogDescription>
          在「{{ libraryName }}」内按语义召回切片，v1 不生成回答。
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
      <form class="flex gap-2" @submit.prevent="emit('search')">
        <Input v-model="queryText" placeholder="输入问题，返回相关切片" />
        <Button type="submit" :disabled="searching || !queryText.trim()">
          <Search class="size-4" />
          检索
        </Button>
      </form>
      <QueryHitList
        :hits="hits"
        :searching="searching"
        :query="matchedQuery"
        :searched="Boolean(matchedQuery)"
      />
    </DialogContent>
  </Dialog>
</template>
