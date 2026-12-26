<script setup lang="ts">
import { Pencil, Save } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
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
import { formatDateTime, formatNumber } from '@/lib/format'
import type { DocumentRead, DocumentUpdate } from '@/types/wiki'

const open = defineModel<boolean>('open', { default: false })

const props = withDefaults(
  defineProps<{
    document: DocumentRead | null
    saving?: boolean
    error?: string
  }>(),
  {
    saving: false,
    error: '',
  },
)

const emit = defineEmits<{
  save: [payload: DocumentUpdate]
}>()

const editing = ref(false)
const editTitle = ref('')
const editContent = ref('')

function resetEdit() {
  editing.value = false
  editTitle.value = props.document?.title ?? ''
  editContent.value = props.document?.content ?? ''
}

watch(
  () => [open.value, props.document?.id] as const,
  ([isOpen]) => {
    if (isOpen) {
      resetEdit()
    }
  },
)

const trimmedTitle = computed(() => editTitle.value.trim())
const trimmedContent = computed(() => editContent.value.trim())

const changed = computed(() => {
  const current = props.document
  if (!current) {
    return false
  }
  return (
    trimmedTitle.value !== current.title || trimmedContent.value !== current.content
  )
})

const canSave = computed(
  () =>
    !props.saving &&
    Boolean(trimmedTitle.value) &&
    Boolean(trimmedContent.value) &&
    changed.value,
)

function startEdit() {
  resetEdit()
  editing.value = true
}

function save() {
  const current = props.document
  if (!current || !canSave.value) {
    return
  }
  const payload: DocumentUpdate = {}
  if (trimmedTitle.value !== current.title) {
    payload.title = trimmedTitle.value
  }
  if (trimmedContent.value !== current.content) {
    payload.content = trimmedContent.value
  }
  emit('save', payload)
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="flex max-h-[85svh] max-w-2xl flex-col">
      <DialogHeader>
        <DialogTitle class="pr-6 truncate">
          {{ editing ? '编辑文档' : (document?.title ?? '文档详情') }}
        </DialogTitle>
        <DialogDescription v-if="document">
          <template v-if="editing">修改标题或正文；正文变更后会重新切块并重算向量。</template>
          <template v-else>
            {{ formatDateTime(document.created_at) }} ·
            {{ formatNumber(document.content.length) }} 字符
          </template>
        </DialogDescription>
      </DialogHeader>

      <form
        v-if="editing && document"
        class="flex min-h-0 flex-1 flex-col gap-3"
        @submit.prevent="save"
      >
        <div class="flex flex-col gap-1.5">
          <Label for="edit-title">标题</Label>
          <Input
            id="edit-title"
            v-model="editTitle"
            required
            maxlength="500"
            :disabled="saving"
          />
        </div>
        <div class="flex min-h-0 flex-1 flex-col gap-1.5">
          <Label for="edit-content">正文</Label>
          <Textarea
            id="edit-content"
            v-model="editContent"
            required
            class="scrollbar-thin min-h-56 flex-1 resize-none font-mono text-xs leading-relaxed"
            :disabled="saving"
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
          <Button type="button" variant="outline" :disabled="saving" @click="resetEdit">
            取消编辑
          </Button>
          <Button type="submit" :disabled="!canSave">
            <Save class="size-3.5" />
            {{ saving ? '保存中…' : '保存修改' }}
          </Button>
        </DialogFooter>
      </form>

      <template v-else>
        <div class="scrollbar-thin bg-muted min-h-0 flex-1 overflow-y-auto rounded-md p-3">
          <p class="text-sm leading-relaxed whitespace-pre-wrap">{{ document?.content }}</p>
        </div>
        <DialogFooter>
          <Button type="button" variant="outline" @click="open = false">关闭</Button>
          <Button type="button" :disabled="!document" @click="startEdit">
            <Pencil class="size-3.5" />
            编辑
          </Button>
        </DialogFooter>
      </template>
    </DialogContent>
  </Dialog>
</template>
