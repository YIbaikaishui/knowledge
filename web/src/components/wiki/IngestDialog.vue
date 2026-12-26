<script setup lang="ts">
import { FileUp, Upload, X } from '@lucide/vue'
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
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'
import type { IngestPayload } from '@/types/wiki'

const ACCEPTED_EXTENSIONS = ['.txt', '.md', '.markdown', '.json', '.csv']
const MAX_FILE_BYTES = 2 * 1024 * 1024

const open = defineModel<boolean>('open', { default: false })

const props = withDefaults(
  defineProps<{
    pending?: boolean
    error?: string
  }>(),
  {
    pending: false,
    error: '',
  },
)

const emit = defineEmits<{
  submit: [payload: IngestPayload]
}>()

const mode = ref<string>('text')
const title = ref('')
const content = ref('')
const selectedFile = ref<File | null>(null)
const dragActive = ref(false)
const localError = ref('')
/** Title auto-filled from the picked filename; replaced when another file is picked. */
const autoTitle = ref('')
const fileInput = ref<HTMLInputElement | null>(null)

const displayedError = computed(() => localError.value || props.error)

const canSubmit = computed(() => {
  if (props.pending) {
    return false
  }
  if (mode.value === 'file') {
    return selectedFile.value !== null
  }
  return Boolean(title.value.trim() && content.value.trim())
})

watch(open, (value) => {
  if (value) {
    mode.value = 'text'
    title.value = ''
    content.value = ''
    selectedFile.value = null
    dragActive.value = false
    localError.value = ''
    autoTitle.value = ''
  }
})

function fileExtension(name: string) {
  const index = name.lastIndexOf('.')
  return index === -1 ? '' : name.slice(index).toLowerCase()
}

function formatFileSize(bytes: number) {
  if (bytes < 1024) {
    return `${bytes} B`
  }
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`
  }
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

function validateFile(file: File): string {
  if (!ACCEPTED_EXTENSIONS.includes(fileExtension(file.name))) {
    return `不支持的文件类型，仅支持 ${ACCEPTED_EXTENSIONS.join(' / ')}`
  }
  if (file.size === 0) {
    return '文件内容为空，请选择有内容的文件'
  }
  if (file.size > MAX_FILE_BYTES) {
    return '文件超过 2 MB 上限'
  }
  return ''
}

function chooseFile(file: File | null | undefined) {
  if (!file) {
    return
  }
  const message = validateFile(file)
  if (message) {
    localError.value = message
    selectedFile.value = null
    return
  }
  localError.value = ''
  selectedFile.value = file
  const derived = file.name.replace(/\.[^.]+$/, '') || file.name
  if (!title.value.trim() || title.value === autoTitle.value) {
    title.value = derived
  }
  autoTitle.value = derived
}

function clearFile() {
  selectedFile.value = null
  localError.value = ''
  if (fileInput.value) {
    fileInput.value.value = ''
  }
}

function openFilePicker() {
  if (!props.pending) {
    fileInput.value?.click()
  }
}

function onFileInputChange(event: Event) {
  const input = event.target as HTMLInputElement
  chooseFile(input.files?.[0])
  // Allow picking the same file again after removing it.
  input.value = ''
}

function onDragOver(event: DragEvent) {
  event.preventDefault()
  if (!props.pending) {
    dragActive.value = true
  }
}

function onDragLeave(event: DragEvent) {
  event.preventDefault()
  dragActive.value = false
}

function onDrop(event: DragEvent) {
  event.preventDefault()
  dragActive.value = false
  if (props.pending) {
    return
  }
  chooseFile(event.dataTransfer?.files?.[0])
}

function switchMode(next: string | number | undefined) {
  if (next === undefined) {
    return
  }
  mode.value = String(next)
  localError.value = ''
}

function submit() {
  if (!canSubmit.value) {
    return
  }
  const nextTitle = title.value.trim()
  if (mode.value === 'file') {
    if (selectedFile.value) {
      emit('submit', { kind: 'file', title: nextTitle, file: selectedFile.value })
    }
    return
  }
  emit('submit', { kind: 'text', title: nextTitle, content: content.value.trim() })
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="max-w-xl">
      <form class="flex flex-col gap-4" @submit.prevent="submit">
        <DialogHeader>
          <DialogTitle>导入文档</DialogTitle>
          <DialogDescription>
            粘贴文本或上传 UTF-8 文本文件，后端会切块并向量化后入库。
          </DialogDescription>
        </DialogHeader>

        <Tabs :model-value="mode" class="gap-4" @update:model-value="switchMode">
          <TabsList class="grid w-full grid-cols-2">
            <TabsTrigger value="text">粘贴文本</TabsTrigger>
            <TabsTrigger value="file">上传文件</TabsTrigger>
          </TabsList>

          <TabsContent value="text" class="flex flex-col gap-3">
            <div class="flex flex-col gap-1.5">
              <Label for="doc-title">标题</Label>
              <Input
                id="doc-title"
                v-model="title"
                required
                maxlength="500"
                :disabled="pending"
                placeholder="给这篇文档起个名字"
              />
            </div>
            <div class="flex flex-col gap-1.5">
              <Label for="doc-content">正文</Label>
              <Textarea
                id="doc-content"
                v-model="content"
                required
                class="min-h-44"
                :disabled="pending"
                placeholder="粘贴要入库的文本内容"
              />
            </div>
          </TabsContent>

          <TabsContent value="file" class="flex flex-col gap-3">
            <div class="flex flex-col gap-1.5">
              <Label for="upload-title">标题（可选）</Label>
              <Input
                id="upload-title"
                v-model="title"
                maxlength="500"
                :disabled="pending"
                placeholder="留空则使用文件名（不含扩展名）"
              />
            </div>

            <input
              ref="fileInput"
              type="file"
              class="sr-only"
              tabindex="-1"
              :accept="ACCEPTED_EXTENSIONS.join(',')"
              :disabled="pending"
              aria-label="选择要上传的文本文件"
              @change="onFileInputChange"
            />

            <div
              v-if="!selectedFile"
              role="button"
              tabindex="0"
              :aria-disabled="pending"
              class="flex min-h-36 cursor-pointer flex-col items-center justify-center gap-2 rounded-lg border border-dashed px-4 py-6 text-center transition-colors outline-none focus-visible:ring-2 focus-visible:ring-ring/50"
              :class="
                dragActive
                  ? 'border-primary bg-primary/5'
                  : 'border-input hover:border-primary/60 hover:bg-muted/40'
              "
              @click="openFilePicker"
              @keydown.enter.prevent="openFilePicker"
              @keydown.space.prevent="openFilePicker"
              @dragenter.prevent
              @dragover="onDragOver"
              @dragleave="onDragLeave"
              @drop="onDrop"
            >
              <div class="pointer-events-none flex flex-col items-center gap-1.5">
                <Upload class="text-muted-foreground size-6" />
                <p class="text-sm font-medium">
                  {{ dragActive ? '松开鼠标即可添加文件' : '拖拽文件到这里，或点击选择文件' }}
                </p>
                <p class="text-muted-foreground text-xs">
                  支持 {{ ACCEPTED_EXTENSIONS.join(' / ') }}，UTF-8 文本，不超过 2 MB
                </p>
              </div>
            </div>

            <div
              v-else
              class="bg-muted/40 flex items-center gap-3 rounded-lg border px-3 py-2.5"
            >
              <FileUp class="text-primary size-5 shrink-0" />
              <div class="min-w-0 flex-1">
                <p class="truncate text-sm font-medium">{{ selectedFile.name }}</p>
                <p class="text-muted-foreground text-xs">
                  {{ formatFileSize(selectedFile.size) }} · 将作为新文档导入当前知识库
                </p>
              </div>
              <button
                type="button"
                class="text-muted-foreground hover:text-foreground inline-flex size-6 shrink-0 cursor-pointer items-center justify-center rounded-sm transition-colors"
                :disabled="pending"
                aria-label="移除已选文件"
                title="移除已选文件"
                @click="clearFile"
              >
                <X class="size-4" />
              </button>
            </div>
          </TabsContent>
        </Tabs>

        <p
          v-if="displayedError"
          class="border-destructive/30 bg-destructive/5 text-destructive rounded-md border px-3 py-2 text-xs"
          role="alert"
        >
          {{ displayedError }}
        </p>

        <DialogFooter>
          <Button type="button" variant="outline" :disabled="pending" @click="open = false">
            取消
          </Button>
          <Button type="submit" :disabled="!canSubmit">
            {{ pending ? '导入中…' : '导入' }}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
</template>
