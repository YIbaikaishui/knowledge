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

const props = withDefaults(
  defineProps<{
    title?: string
    description?: string
    submitText?: string
    initialName?: string
    pending?: boolean
    error?: string
  }>(),
  {
    title: '新建知识库',
    description: '知识库是检索隔离的边界，文档只属于一个库。',
    submitText: '创建',
    initialName: '',
    pending: false,
    error: '',
  },
)

const emit = defineEmits<{
  submit: [name: string]
}>()

const name = ref('')

watch(
  () => open.value,
  (value) => {
    if (value) {
      name.value = props.initialName
    }
  },
)

function submit() {
  const trimmed = name.value.trim()
  if (!trimmed || props.pending) {
    return
  }
  emit('submit', trimmed)
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="max-w-sm">
      <form class="flex flex-col gap-4" @submit.prevent="submit">
        <DialogHeader>
          <DialogTitle>{{ title }}</DialogTitle>
          <DialogDescription>{{ description }}</DialogDescription>
        </DialogHeader>
        <div class="flex flex-col gap-1.5">
          <Label for="library-name">名称</Label>
          <Input
            id="library-name"
            v-model="name"
            required
            maxlength="255"
            :disabled="pending"
            autocomplete="off"
          />
        </div>
        <p
          v-if="error"
          class="border-destructive/30 bg-destructive/5 text-destructive rounded-md border px-3 py-2 text-xs"
          role="alert"
        >
          {{ error }}
        </p>
        <DialogFooter>
          <Button type="button" variant="outline" :disabled="pending" @click="open = false">
            取消
          </Button>
          <Button type="submit" :disabled="pending || !name.trim()">
            {{ pending ? '处理中…' : submitText }}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
</template>
