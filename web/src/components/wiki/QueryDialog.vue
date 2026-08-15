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
import type { QueryHit } from '@/types/wiki'

const open = defineModel<boolean>('open', { default: false })
const queryText = defineModel<string>('queryText', { default: '' })

defineProps<{
  hits: QueryHit[]
  searching: boolean
  libraryName: string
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
      <form class="flex gap-2" @submit.prevent="emit('search')">
        <Input v-model="queryText" placeholder="输入问题，返回相关切片" />
        <Button type="submit" :disabled="searching">
          <Search class="size-4" />
          检索
        </Button>
      </form>
      <QueryHitList :hits="hits" :searching="searching" />
    </DialogContent>
  </Dialog>
</template>
