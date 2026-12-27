<script setup lang="ts">
import { Pencil, Save } from '@lucide/vue'
import { computed, nextTick, ref, watch } from 'vue'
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
import { formatDateTime, formatNumber } from '@/lib/format'
import type { ChunkPreview, DocumentRead, DocumentUpdate } from '@/types/wiki'

const open = defineModel<boolean>('open', { default: false })

const props = withDefaults(
  defineProps<{
    document: DocumentRead | null
    saving?: boolean
    error?: string
    chunks?: ChunkPreview[]
    chunksLoading?: boolean
    chunksError?: string
    /** Tab to show when the dialog opens; defaults to the raw content. */
    initialTab?: 'content' | 'chunks'
    /** Chunk ordinal to highlight and scroll to in the preview tab. */
    focusChunkIndex?: number | null
  }>(),
  {
    saving: false,
    error: '',
    chunks: () => [],
    chunksLoading: false,
    chunksError: '',
    initialTab: 'content',
    focusChunkIndex: null,
  },
)

const emit = defineEmits<{
  save: [payload: DocumentUpdate]
  'load-chunks': []
}>()

const editing = ref(false)
const editTitle = ref('')
const editContent = ref('')
const viewTab = ref<string>('content')
const chunkList = ref<HTMLElement | null>(null)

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
      viewTab.value = props.initialTab
      if (viewTab.value === 'chunks') {
        emit('load-chunks')
      }
    }
  },
)

watch(viewTab, (tab) => {
  if (tab === 'chunks' && open.value) {
    emit('load-chunks')
  }
})

watch(
  () =>
    [viewTab.value, props.chunksLoading, props.chunks.length, props.focusChunkIndex] as const,
  async ([tab, loading, length, focus]) => {
    if (tab !== 'chunks' || loading || length === 0 || focus === null) {
      return
    }
    await nextTick()
    const target = chunkList.value?.querySelector(`[data-chunk-index="${focus}"]`)
    target?.scrollIntoView({ block: 'center' })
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
    <DialogContent class="flex max-h-[85svh] max-w-2xl flex-col overflow-hidden">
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
        <Tabs v-model="viewTab" class="flex min-h-0 flex-1 flex-col gap-2">
          <TabsList class="shrink-0">
            <TabsTrigger value="content">原文</TabsTrigger>
            <TabsTrigger value="chunks">分块预览</TabsTrigger>
          </TabsList>
          <TabsContent value="content" class="flex min-h-0 flex-1 flex-col">
            <div
              class="scrollbar-thin bg-muted max-h-[58svh] min-h-0 flex-1 overflow-y-auto rounded-md p-3"
            >
              <p class="text-sm leading-relaxed whitespace-pre-wrap">{{ document?.content }}</p>
            </div>
          </TabsContent>
          <TabsContent value="chunks" class="flex min-h-0 flex-1 flex-col">
            <div
              ref="chunkList"
              class="scrollbar-thin max-h-[58svh] min-h-0 flex-1 overflow-y-auto pr-1"
            >
              <p v-if="chunksLoading" class="text-muted-foreground text-sm">加载分块中…</p>
              <div
                v-else-if="chunksError"
                class="border-destructive/30 bg-destructive/5 text-destructive flex items-center justify-between gap-2 rounded-md border px-3 py-2 text-xs"
                role="alert"
              >
                <span>{{ chunksError }}</span>
                <button
                  type="button"
                  class="shrink-0 cursor-pointer underline underline-offset-2"
                  @click="emit('load-chunks')"
                >
                  重新加载
                </button>
              </div>
              <p v-else-if="chunks.length === 0" class="text-muted-foreground text-sm">
                该文档暂无分块。
              </p>
              <template v-else>
                <p class="text-muted-foreground mb-2 text-xs">
                  共 {{ chunks.length }} 个分块 · 按序号升序排列
                </p>
                <div class="flex flex-col gap-2">
                  <article
                    v-for="chunk in chunks"
                    :key="chunk.chunk_index"
                    :data-chunk-index="chunk.chunk_index"
                    :class="[
                      'rounded-lg border p-3 transition-colors',
                      focusChunkIndex === chunk.chunk_index
                        ? 'border-primary bg-primary/5 ring-primary/30 ring-2'
                        : '',
                    ]"
                  >
                    <div class="mb-1.5 flex flex-wrap items-center gap-2 text-xs">
                      <span
                        class="bg-primary/10 text-primary inline-flex items-center rounded-full px-2 py-0.5 font-medium"
                      >
                        分块 #{{ chunk.chunk_index + 1 }}
                      </span>
                      <span class="text-muted-foreground">序号 {{ chunk.chunk_index }}</span>
                      <span
                        class="bg-muted text-muted-foreground ml-auto rounded-full px-2 py-0.5 font-mono"
                      >
                        {{ formatNumber(chunk.char_count) }} 字符
                      </span>
                    </div>
                    <p
                      class="font-mono text-xs leading-relaxed break-words whitespace-pre-wrap"
                    >
                      {{ chunk.content }}
                    </p>
                  </article>
                </div>
              </template>
            </div>
          </TabsContent>
        </Tabs>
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
