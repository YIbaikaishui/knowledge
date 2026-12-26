<script setup lang="ts">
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
import { Select } from '@/components/ui/select'
import { Textarea } from '@/components/ui/textarea'
import { MEMORY_LAYERS, memoryLayerMeta, parseTagInput } from '@/lib/memory'
import type { MemoryCreate, MemoryLayer, MemoryRead } from '@/types/memory'

const MAX_CONTENT_LENGTH = 8000

const open = defineModel<boolean>('open', { default: false })

const props = withDefaults(
  defineProps<{
    /** Memory being edited; `null` means the dialog creates a new one. */
    memory?: MemoryRead | null
    /** Known scopes offered as suggestions for the scope input. */
    scopes?: string[]
    pending?: boolean
    error?: string
  }>(),
  {
    memory: null,
    scopes: () => [],
    pending: false,
    error: '',
  },
)

const emit = defineEmits<{
  submit: [payload: MemoryCreate]
}>()

const layer = ref<string>('fact')
const scope = ref('global')
const title = ref('')
const content = ref('')
const tags = ref('')
const sourceRef = ref('')
const localError = ref('')

const isEdit = computed(() => props.memory !== null)
const dialogTitle = computed(() => (isEdit.value ? '编辑记忆' : '新建记忆'))
const dialogDescription = computed(() =>
  isEdit.value
    ? '修改记忆的层级、scope、正文或标签；仅正文变化时会重建向量。'
    : '写入一条分层记忆：L0 原始记录、L1 原子事实，或 L2 稳定偏好 / 决策。',
)
const layerHint = computed(() => memoryLayerMeta(layer.value).hint)
const trimmedContent = computed(() => content.value.trim())
const displayedError = computed(() => localError.value || props.error)
const canSubmit = computed(
  () =>
    !props.pending &&
    trimmedContent.value.length > 0 &&
    trimmedContent.value.length <= MAX_CONTENT_LENGTH,
)

watch(open, (value) => {
  if (!value) {
    return
  }
  const target = props.memory
  layer.value = target?.layer ?? 'fact'
  scope.value = target?.scope ?? 'global'
  title.value = target?.title ?? ''
  content.value = target?.content ?? ''
  tags.value = target ? target.tags.join(', ') : ''
  sourceRef.value = target?.source_ref ?? ''
  localError.value = ''
})

function submit() {
  if (!canSubmit.value) {
    return
  }
  const trimmedTitle = title.value.trim()
  const trimmedScope = scope.value.trim()
  const payload: MemoryCreate = {
    content: trimmedContent.value,
    layer: layer.value as MemoryLayer,
    tags: parseTagInput(tags.value),
    // Blank clears the reference on edit; on create the backend stores null either way.
    source_ref: sourceRef.value.trim() || null,
  }
  if (trimmedScope) {
    payload.scope = trimmedScope
  }
  if (trimmedTitle) {
    // On edit an empty title keeps the stored title; on create it is derived from content.
    payload.title = trimmedTitle
  }
  emit('submit', payload)
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="max-w-xl">
      <form class="flex flex-col gap-4" @submit.prevent="submit">
        <DialogHeader>
          <DialogTitle>{{ dialogTitle }}</DialogTitle>
          <DialogDescription>{{ dialogDescription }}</DialogDescription>
        </DialogHeader>

        <div class="grid gap-3 sm:grid-cols-2">
          <div class="flex flex-col gap-1.5">
            <Label for="memory-layer">层级</Label>
            <Select id="memory-layer" v-model="layer" :disabled="pending">
              <option v-for="option in MEMORY_LAYERS" :key="option.value" :value="option.value">
                {{ option.optionLabel }}
              </option>
            </Select>
            <p class="text-muted-foreground text-xs">{{ layerHint }}</p>
          </div>
          <div class="flex flex-col gap-1.5">
            <Label for="memory-scope">Scope</Label>
            <Input
              id="memory-scope"
              v-model="scope"
              list="memory-scope-options"
              maxlength="100"
              :disabled="pending"
              placeholder="global 或项目名"
            />
            <datalist id="memory-scope-options">
              <option v-for="item in scopes" :key="item" :value="item" />
            </datalist>
            <p class="text-muted-foreground text-xs">按项目或主题分组，默认 global</p>
          </div>
        </div>

        <div class="flex flex-col gap-1.5">
          <Label for="memory-title">标题（可选）</Label>
          <Input
            id="memory-title"
            v-model="title"
            maxlength="200"
            :disabled="pending"
            :placeholder="isEdit ? '留空保持原标题' : '留空则由正文首行推导'"
          />
        </div>

        <div class="flex flex-col gap-1.5">
          <Label for="memory-content">正文</Label>
          <Textarea
            id="memory-content"
            v-model="content"
            required
            class="min-h-32"
            :disabled="pending"
            placeholder="一条记忆只讲一件事，例如：生产环境使用蓝绿部署，发布前先放量 5%。"
          />
          <p class="text-muted-foreground text-xs">
            向量由正文生成，修改正文会重建向量；{{ trimmedContent.length }} /
            {{ MAX_CONTENT_LENGTH }}
          </p>
        </div>

        <div class="grid gap-3 sm:grid-cols-2">
          <div class="flex flex-col gap-1.5">
            <Label for="memory-tags">标签（可选）</Label>
            <Input
              id="memory-tags"
              v-model="tags"
              :disabled="pending"
              placeholder="逗号分隔，如 architecture, pgvector"
            />
          </div>
          <div class="flex flex-col gap-1.5">
            <Label for="memory-source-ref">来源引用（可选）</Label>
            <Input
              id="memory-source-ref"
              v-model="sourceRef"
              maxlength="500"
              :disabled="pending"
              placeholder="会话 id 或仓库相对路径"
            />
          </div>
        </div>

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
            {{ pending ? '保存中…' : isEdit ? '保存' : '写入' }}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
</template>
