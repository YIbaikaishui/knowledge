<script setup lang="ts">
import { ref, watch } from 'vue'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'

const open = defineModel<boolean>('open', { default: false })

const emit = defineEmits<{
  submit: [payload: { title: string; content: string }]
}>()

const title = ref('')
const content = ref('')
const pending = ref(false)

watch(open, (value) => {
  if (value) {
    title.value = ''
    content.value = ''
    pending.value = false
  }
})

async function submit() {
  const nextTitle = title.value.trim()
  const nextContent = content.value.trim()
  if (!nextTitle || !nextContent) {
    return
  }
  pending.value = true
  emit('submit', { title: nextTitle, content: nextContent })
  pending.value = false
  open.value = false
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent>
      <form class="flex flex-col gap-4" @submit.prevent="submit">
        <DialogHeader>
          <DialogTitle>导入文档</DialogTitle>
          <DialogDescription>写入标题与正文，后端会切块并向量化后入库。</DialogDescription>
        </DialogHeader>
        <div class="flex flex-col gap-1.5">
          <Label for="doc-title">标题</Label>
          <Input id="doc-title" v-model="title" required maxlength="500" />
        </div>
        <div class="flex flex-col gap-1.5">
          <Label for="doc-content">正文</Label>
          <Textarea id="doc-content" v-model="content" required class="min-h-40" />
        </div>
        <DialogFooter>
          <Button type="button" variant="outline" @click="open = false">取消</Button>
          <Button type="submit" :disabled="pending">{{ pending ? '导入中…' : '导入' }}</Button>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
</template>
