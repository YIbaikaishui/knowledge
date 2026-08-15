<script setup lang="ts">
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { formatDateTime, formatNumber } from '@/lib/format'
import type { DocumentRead } from '@/types/wiki'

const open = defineModel<boolean>('open', { default: false })

defineProps<{
  document: DocumentRead | null
}>()
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="flex max-h-[80svh] max-w-2xl flex-col">
      <DialogHeader>
        <DialogTitle class="pr-6 truncate">{{ document?.title ?? '文档详情' }}</DialogTitle>
        <DialogDescription v-if="document">
          {{ formatDateTime(document.created_at) }} · {{ formatNumber(document.content.length) }} 字符
        </DialogDescription>
      </DialogHeader>
      <div class="scrollbar-thin bg-muted min-h-0 flex-1 overflow-y-auto rounded-md p-3">
        <p class="text-sm leading-relaxed whitespace-pre-wrap">{{ document?.content }}</p>
      </div>
    </DialogContent>
  </Dialog>
</template>
