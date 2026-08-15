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

const open = defineModel<boolean>('open', { default: false })

const emit = defineEmits<{
  submit: [name: string]
}>()

const name = ref('')

watch(open, (value) => {
  if (value) {
    name.value = ''
  }
})

function submit() {
  const trimmed = name.value.trim()
  if (!trimmed) {
    return
  }
  emit('submit', trimmed)
  open.value = false
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="max-w-sm">
      <form class="flex flex-col gap-4" @submit.prevent="submit">
        <DialogHeader>
          <DialogTitle>新建知识库</DialogTitle>
          <DialogDescription>知识库是检索隔离的边界，文档只属于一个库。</DialogDescription>
        </DialogHeader>
        <div class="flex flex-col gap-1.5">
          <Label for="library-name">名称</Label>
          <Input id="library-name" v-model="name" required maxlength="255" />
        </div>
        <DialogFooter>
          <Button type="button" variant="outline" @click="open = false">取消</Button>
          <Button type="submit">创建</Button>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
</template>
