<script setup lang="ts">
import {
  BookOpen,
  Eye,
  FileText,
  Hash,
  Layers,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  Trash2,
  Upload,
} from '@lucide/vue'
import { computed, onMounted, reactive, ref, watch } from 'vue'
import PageHeader from '@/components/console/PageHeader.vue'
import StatStrip, { type StatItem } from '@/components/console/StatStrip.vue'
import SystemStatus from '@/components/console/SystemStatus.vue'
import { ProSearchField, ProTable, type ProColumn } from '@/components/pro-table'
import { Button } from '@/components/ui/button'
import { ConfirmDialog } from '@/components/ui/confirm-dialog'
import { Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import DocumentViewDialog from '@/components/wiki/DocumentViewDialog.vue'
import IngestDialog from '@/components/wiki/IngestDialog.vue'
import LibraryCreateDialog from '@/components/wiki/LibraryCreateDialog.vue'
import QueryDialog from '@/components/wiki/QueryDialog.vue'
import { useWiki } from '@/composables/useWiki'
import { apiErrorMessage } from '@/lib/api-error'
import { formatDateTime, formatNumber } from '@/lib/format'
import type {
  AskCitation,
  DocumentRead,
  DocumentUpdate,
  IngestPayload,
  LibraryRead,
} from '@/types/wiki'

type DocumentRow = DocumentRead & { chars: number }
type DocumentViewTarget = { tab: 'content' | 'chunks'; chunkIndex?: number | null }

const {
  libraries,
  documents,
  health,
  demoMode,
  selectedLibraryId,
  hits,
  lastQuery,
  askResult,
  askError,
  asking,
  lastAskQuery,
  chunks,
  chunksLoading,
  chunksError,
  queryText,
  retrievalMode,
  loading,
  searching,
  error,
  load,
  selectLibrary,
  createLibrary,
  renameLibrary,
  removeLibrary,
  ingest,
  upload,
  fetchDocument,
  updateDocument,
  reindexDocument,
  reindexAll,
  loadChunks,
  removeDocument,
  search,
  ask,
} = useWiki()

const columns: ProColumn[] = [
  { key: 'title', title: '文档标题', sortable: true, primary: true },
  { key: 'chars', title: '字符数', width: '110px', align: 'right', sortable: true },
  { key: 'created_at', title: '创建时间', width: '180px', sortable: true },
  { key: 'actions', title: '操作', width: '236px', align: 'center', hideable: false },
]

/** Draft values live in the search form; `applied` is what the table filters on. */
const draft = reactive({ libraryId: null as number | null, title: '' })
const applied = reactive({ title: '' })

const selected = ref<(string | number)[]>([])
const actionError = ref('')
const actionNotice = ref('')

const ingestOpen = ref(false)
const ingestPending = ref(false)
const ingestError = ref('')

const queryOpen = ref(false)

const libraryDialogOpen = ref(false)
const libraryDialogMode = ref<'create' | 'rename'>('create')
const libraryDialogError = ref('')
const libraryPending = ref(false)
const pendingLibraryDelete = ref<LibraryRead | null>(null)
const confirmLibraryOpen = ref(false)

const viewing = ref<DocumentRead | null>(null)
const viewOpen = ref(false)
const viewInitialTab = ref<'content' | 'chunks'>('content')
const viewFocusChunk = ref<number | null>(null)
const documentSaving = ref(false)
const documentSaveError = ref('')
const reindexingId = ref<number | null>(null)
const confirmReindexAllOpen = ref(false)
const batchReindexing = ref(false)

const pendingDelete = ref<number[]>([])
const confirmOpen = ref(false)

const currentLibrary = computed(() =>
  libraries.value.find((library) => library.id === selectedLibraryId.value),
)

/** Only non-default libraries can be renamed or deleted. */
const canManageCurrentLibrary = computed(
  () => Boolean(currentLibrary.value && !currentLibrary.value.is_default),
)

const rows = computed<DocumentRow[]>(() =>
  documents.value
    .filter((document) => {
      const keyword = applied.title.toLowerCase()
      return !keyword || document.title.toLowerCase().includes(keyword)
    })
    .map((document) => ({ ...document, chars: document.content.length })),
)

const confirmDescription = computed(() =>
  pendingDelete.value.length > 1
    ? `将删除 ${pendingDelete.value.length} 篇文档及其全部切片，此操作不可撤销。`
    : '将删除该文档及其全部切片，此操作不可撤销。',
)

const libraryDialogTitle = computed(() =>
  libraryDialogMode.value === 'rename' ? '重命名知识库' : '新建知识库',
)
const libraryDialogDescription = computed(() =>
  libraryDialogMode.value === 'rename'
    ? '修改当前知识库的名称，不会影响其中的文档与切片。'
    : '知识库是检索隔离的边界，文档只属于一个库。',
)
const libraryDialogSubmitText = computed(() =>
  libraryDialogMode.value === 'rename' ? '保存' : '创建',
)
const libraryDialogInitialName = computed(() =>
  libraryDialogMode.value === 'rename' ? (currentLibrary.value?.name ?? '') : '',
)
const libraryDeleteDescription = computed(() =>
  pendingLibraryDelete.value
    ? `将删除知识库「${pendingLibraryDelete.value.name}」及其全部文档与切片，此操作不可撤销。`
    : '',
)
const reindexAllDescription = computed(() => {
  const name = currentLibrary.value?.name ?? '当前知识库'
  const model = health.value
    ? `当前 embedding 模型（${health.value.embedding_model}，${health.value.embedding_dimension} 维）`
    : '当前 embedding 模型'
  return `将按${model}重算知识库「${name}」内全部文档的分块向量（不重新切块），已有向量会被覆盖，文档较多时需要一些时间。`
})

watch(selectedLibraryId, (id) => {
  draft.libraryId = id
  selected.value = []
})

onMounted(() => {
  void load()
})

async function run(action: () => Promise<void>) {
  actionError.value = ''
  actionNotice.value = ''
  try {
    await action()
  } catch (err) {
    actionError.value = apiErrorMessage(err)
  }
}

async function onSearch() {
  actionNotice.value = ''
  if (draft.libraryId !== null && draft.libraryId !== selectedLibraryId.value) {
    await run(() => selectLibrary(draft.libraryId as number))
  }
  applied.title = draft.title.trim()
}

async function onReset() {
  draft.title = ''
  applied.title = ''
  if (draft.libraryId !== selectedLibraryId.value && selectedLibraryId.value !== null) {
    draft.libraryId = selectedLibraryId.value
  }
  await run(load)
}

function openCreateLibrary() {
  libraryDialogMode.value = 'create'
  libraryDialogError.value = ''
  libraryDialogOpen.value = true
}

function openRenameLibrary() {
  if (!canManageCurrentLibrary.value) {
    return
  }
  libraryDialogMode.value = 'rename'
  libraryDialogError.value = ''
  libraryDialogOpen.value = true
}

async function submitLibrary(name: string) {
  libraryPending.value = true
  libraryDialogError.value = ''
  actionError.value = ''
  actionNotice.value = ''
  try {
    if (libraryDialogMode.value === 'rename' && currentLibrary.value) {
      const target = currentLibrary.value
      const updated = await renameLibrary(target.id, name)
      actionNotice.value = `已将知识库「${target.name}」重命名为「${updated.name}」`
    } else {
      await createLibrary(name)
      actionNotice.value = `已创建知识库「${name}」`
    }
    libraryDialogOpen.value = false
  } catch (err) {
    libraryDialogError.value = apiErrorMessage(err)
  } finally {
    libraryPending.value = false
  }
}

function askDeleteLibrary() {
  if (!canManageCurrentLibrary.value || !currentLibrary.value) {
    return
  }
  pendingLibraryDelete.value = currentLibrary.value
  confirmLibraryOpen.value = true
}

async function confirmLibraryDelete() {
  const target = pendingLibraryDelete.value
  confirmLibraryOpen.value = false
  if (!target) {
    return
  }
  await run(async () => {
    await removeLibrary(target.id)
    applied.title = ''
    draft.title = ''
    actionNotice.value = `已删除知识库「${target.name}」`
  })
  pendingLibraryDelete.value = null
}

function openIngest() {
  ingestError.value = ''
  ingestOpen.value = true
}

function ingestTitle(payload: IngestPayload) {
  if (payload.title) {
    return payload.title
  }
  return payload.kind === 'file'
    ? payload.file.name.replace(/\.[^.]+$/, '') || payload.file.name
    : payload.title
}

async function submitIngest(payload: IngestPayload) {
  ingestPending.value = true
  ingestError.value = ''
  actionError.value = ''
  actionNotice.value = ''
  try {
    if (payload.kind === 'text') {
      await ingest(payload.title, payload.content)
    } else {
      await upload(payload.title, payload.file)
    }
    applied.title = ''
    draft.title = ''
    ingestOpen.value = false
    actionNotice.value = `已导入《${ingestTitle(payload)}》`
  } catch (err) {
    ingestError.value = apiErrorMessage(err)
  } finally {
    ingestPending.value = false
  }
}

function askDelete(ids: number[]) {
  if (ids.length === 0) {
    return
  }
  pendingDelete.value = ids
  confirmOpen.value = true
}

async function confirmDelete() {
  const ids = pendingDelete.value
  confirmOpen.value = false
  await run(async () => {
    for (const id of ids) {
      await removeDocument(id)
    }
    selected.value = selected.value.filter((key) => !ids.includes(Number(key)))
    actionNotice.value = `已删除 ${ids.length} 篇文档`
  })
  pendingDelete.value = []
}

function presentDocument(
  document: DocumentRead,
  target?: DocumentViewTarget,
  refresh = true,
) {
  viewing.value = document
  viewInitialTab.value = target?.tab ?? 'content'
  viewFocusChunk.value = target?.chunkIndex ?? null
  viewOpen.value = true
  documentSaveError.value = ''
  if (!refresh) {
    return
  }
  void (async () => {
    try {
      const fresh = await fetchDocument(document.id)
      if (viewing.value?.id === fresh.id) {
        viewing.value = fresh
      }
    } catch {
      // Keep showing the list snapshot if the detail refresh fails.
    }
  })()
}

function openView(document: DocumentRead) {
  presentDocument(document)
}

function onLoadChunks() {
  if (viewing.value) {
    void loadChunks(viewing.value.id)
  }
}

async function onOpenCitation(citation: AskCitation) {
  actionError.value = ''
  actionNotice.value = ''
  queryOpen.value = false
  try {
    const document = await fetchDocument(citation.document_id)
    presentDocument(document, { tab: 'chunks', chunkIndex: citation.chunk_index }, false)
  } catch (err) {
    actionError.value = `打开引用来源失败：${apiErrorMessage(err)}`
  }
}

async function saveDocument(payload: DocumentUpdate) {
  const target = viewing.value
  if (!target) {
    return
  }
  documentSaving.value = true
  documentSaveError.value = ''
  actionError.value = ''
  actionNotice.value = ''
  try {
    const updated = await updateDocument(target.id, payload)
    viewing.value = updated
    viewOpen.value = false
    actionNotice.value =
      payload.content !== undefined
        ? `已保存《${updated.title}》并重建切片向量`
        : `已保存《${updated.title}》`
  } catch (err) {
    documentSaveError.value = apiErrorMessage(err)
  } finally {
    documentSaving.value = false
  }
}

async function onReindex(document: DocumentRead) {
  if (reindexingId.value !== null || batchReindexing.value) {
    return
  }
  reindexingId.value = document.id
  actionError.value = ''
  actionNotice.value = ''
  try {
    const updated = await reindexDocument(document.id)
    if (viewing.value?.id === updated.id) {
      viewing.value = updated
    }
    actionNotice.value = `已按当前模型重建《${updated.title}》的向量`
  } catch (err) {
    actionError.value = `重建向量失败：${apiErrorMessage(err)}`
  } finally {
    reindexingId.value = null
  }
}

function askReindexAll() {
  if (selectedLibraryId.value === null || batchReindexing.value) {
    return
  }
  confirmReindexAllOpen.value = true
}

async function confirmReindexAll() {
  confirmReindexAllOpen.value = false
  if (selectedLibraryId.value === null || batchReindexing.value) {
    return
  }
  const libraryName = currentLibrary.value?.name ?? '当前知识库'
  batchReindexing.value = true
  actionError.value = ''
  actionNotice.value = ''
  try {
    const result = await reindexAll(selectedLibraryId.value)
    actionNotice.value = `已重建「${libraryName}」的向量：${result.reindexed_documents} 篇文档、${result.reindexed_chunks} 个分块`
  } catch (err) {
    actionError.value = `全部重建向量失败：${apiErrorMessage(err)}`
  } finally {
    batchReindexing.value = false
  }
}

function preview(content: string) {
  const trimmed = content.trim()
  return trimmed.length > 400 ? `${trimmed.slice(0, 400)}…` : trimmed
}

const totalChars = computed(() =>
  documents.value.reduce((sum, document) => sum + document.content.length, 0),
)

const stats = computed<StatItem[]>(() => {
  const modeLabel =
    retrievalMode.value === 'hybrid'
      ? '混合 RRF'
      : retrievalMode.value === 'vector'
        ? '语义'
        : '关键词'
  return [
    {
      label: '知识库',
      value: formatNumber(libraries.value.length),
      hint: currentLibrary.value?.name ?? '未选择',
      tone: 'primary',
      icon: Layers,
    },
    {
      label: '文档',
      value: formatNumber(documents.value.length),
      hint: selected.value.length ? `已选 ${selected.value.length} 篇` : '当前知识库',
      tone: 'sky',
      icon: FileText,
    },
    {
      label: '总字符',
      value: formatNumber(totalChars.value),
      hint: '全库正文合计',
      tone: 'violet',
      icon: Hash,
    },
    {
      label: '检索模式',
      value: modeLabel,
      hint: health.value?.embedding_provider === 'hash' ? 'Hash 演示 embedding' : 'pgvector 语义',
      tone: 'emerald',
      icon: Sparkles,
    },
  ]
})</script>

<template>
  <div class="flex h-full min-h-0 flex-col gap-4">
    <PageHeader
      title="Wiki 知识库"
      eyebrow="Knowledge Workspace"
      description="导入文档、切块向量化，用混合检索（向量 + 关键词 · RRF）或 AI 问答召回你的企业知识。"
      :icon="BookOpen"
    >
      <template #actions>
        <SystemStatus />
      </template>
    </PageHeader>

    <StatStrip :items="stats" class="shrink-0" />

    <p
      v-if="error || actionError"
      class="border-destructive/30 bg-destructive/5 text-destructive shrink-0 rounded-lg border px-3 py-2 text-sm"
      role="alert"
    >
      {{ actionError || error }}
    </p>

    <p
      v-if="actionNotice"
      class="flex shrink-0 items-center justify-between gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-300"
      role="status"
    >
      <span>{{ actionNotice }}</span>
      <button
        type="button"
        class="cursor-pointer text-xs opacity-70 transition-opacity hover:opacity-100"
        aria-label="关闭提示"
        @click="actionNotice = ''"
      >
        关闭
      </button>
    </p>

    <p
      v-if="demoMode"
      class="shrink-0 rounded-lg border border-amber-300/60 bg-amber-50 px-3 py-2 text-sm text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-300"
      role="status"
    >
      演示模式：当前使用 Hash embedding，仅原文命中。配置真实 embedding（如 Ollama）后语义检索生效。
    </p>

    <ProTable
      v-model:selected="selected"
      :columns="columns"
      :rows="rows"
      :row-key="(row) => row.id"
      :loading="loading"
      selectable
      expandable
      empty-text="还没有文档。点击「导入文档」写入第一条知识。"
      @search="onSearch"
      @reset="onReset"
      @refresh="run(load)"
    >
      <template #search>
        <ProSearchField label="知识库" for="filter-library">
          <Select id="filter-library" v-model="draft.libraryId">
            <option v-for="library in libraries" :key="library.id" :value="library.id">
              {{ library.name }}{{ library.is_default ? '（默认）' : '' }}
            </option>
          </Select>
        </ProSearchField>
        <ProSearchField label="文档标题" for="filter-title">
          <Input id="filter-title" v-model="draft.title" class="h-8" placeholder="输入标题关键字…" />
        </ProSearchField>
      </template>

      <template #toolbar>
        <Button size="sm" @click="openIngest">
          <Upload class="size-3.5" />
          导入文档
        </Button>
        <Button
          size="sm"
          variant="outline"
          class="border-primary/30 text-primary hover:bg-primary/5"
          @click="queryOpen = true"
        >
          <Search class="size-3.5" />
          检索知识库
        </Button>
        <Button
          size="sm"
          variant="outline"
          :disabled="selectedLibraryId === null || documents.length === 0 || batchReindexing"
          :title="
            documents.length === 0
              ? '当前知识库还没有文档'
              : '按当前 embedding 模型重算当前知识库全部文档的分块向量'
          "
          @click="askReindexAll"
        >
          <RefreshCw :class="['size-3.5', batchReindexing && 'animate-spin']" />
          {{ batchReindexing ? '重建中…' : '全部重建向量' }}
        </Button>
        <span class="bg-border mx-0.5 h-5 w-px" aria-hidden="true" />
        <Button size="sm" variant="outline" @click="openCreateLibrary">
          <Plus class="size-3.5" />
          新建知识库
        </Button>
        <Button
          size="sm"
          variant="outline"
          :disabled="!canManageCurrentLibrary"
          :title="canManageCurrentLibrary ? '重命名当前知识库' : '默认知识库不可重命名'"
          @click="openRenameLibrary"
        >
          <Pencil class="size-3.5" />
          重命名
        </Button>
        <Button
          size="sm"
          variant="outline"
          class="text-destructive hover:bg-destructive/5"
          :disabled="!canManageCurrentLibrary"
          :title="canManageCurrentLibrary ? '删除当前知识库' : '默认知识库不可删除'"
          @click="askDeleteLibrary"
        >
          <Trash2 class="size-3.5" />
          删除知识库
        </Button>
        <Button
          size="sm"
          variant="outline"
          class="text-destructive hover:bg-destructive/5"
          :disabled="selected.length === 0"
          @click="askDelete(selected.map(Number))"
        >
          <Trash2 class="size-3.5" />
          批量删除{{ selected.length ? `（${selected.length}）` : '' }}
        </Button>
      </template>

      <template #cell-title="{ row }">
        <div class="flex min-w-0 items-center gap-2.5">
          <span
            class="bg-primary/8 text-primary flex size-8 shrink-0 items-center justify-center rounded-lg"
            aria-hidden="true"
          >
            <FileText class="size-4" />
          </span>
          <div class="min-w-0">
            <div class="text-foreground truncate font-medium">{{ row.title }}</div>
            <div
              v-if="row.source_path"
              class="text-muted-foreground mt-0.5 truncate font-mono text-[11px] font-normal"
              :title="row.source_path"
            >
              {{ row.source_path }}
            </div>
            <div v-else class="text-muted-foreground mt-0.5 text-[11px]">手动导入</div>
          </div>
        </div>
      </template>

      <template #cell-chars="{ row }">
        <span class="tnum text-muted-foreground text-xs">{{ formatNumber(row.chars) }}</span>
      </template>

      <template #cell-created_at="{ row }">
        <span class="tnum text-muted-foreground text-xs">{{ formatDateTime(row.created_at) }}</span>
      </template>

      <template #cell-actions="{ row }">
        <div class="flex items-center justify-center gap-1">
          <button
            type="button"
            class="text-muted-foreground hover:bg-primary/8 hover:text-primary inline-flex cursor-pointer items-center gap-1 rounded-md px-2 py-1 text-xs transition-colors"
            title="查看与编辑文档"
            @click="openView(row)"
          >
            <Eye class="size-3.5" />
            查看
          </button>
          <button
            type="button"
            class="text-muted-foreground hover:bg-primary/8 hover:text-primary inline-flex cursor-pointer items-center gap-1 rounded-md px-2 py-1 text-xs transition-colors disabled:cursor-not-allowed disabled:opacity-50 disabled:hover:bg-transparent"
            title="按当前 embedding 模型重算该文档的切片向量"
            :disabled="reindexingId !== null || batchReindexing"
            @click="onReindex(row)"
          >
            <RefreshCw :class="['size-3.5', reindexingId === row.id && 'animate-spin']" />
            {{ reindexingId === row.id ? '重建中' : '重建' }}
          </button>
          <button
            type="button"
            class="text-muted-foreground hover:bg-destructive/8 hover:text-destructive inline-flex cursor-pointer items-center gap-1 rounded-md px-2 py-1 text-xs transition-colors"
            @click="askDelete([row.id])"
          >
            <Trash2 class="size-3.5" />
            删除
          </button>
        </div>
      </template>

      <template #expand="{ row }">
        <div class="rounded-lg border bg-background/60 p-3">
          <p class="text-muted-foreground mb-1.5 text-[11px] font-medium">正文预览</p>
          <p class="text-muted-foreground text-xs leading-relaxed whitespace-pre-wrap">
            {{ preview(row.content) }}
          </p>
        </div>
      </template>
    </ProTable>

    <IngestDialog
      v-model:open="ingestOpen"
      :pending="ingestPending"
      :error="ingestError"
      @submit="submitIngest"
    />
    <LibraryCreateDialog
      v-model:open="libraryDialogOpen"
      :title="libraryDialogTitle"
      :description="libraryDialogDescription"
      :submit-text="libraryDialogSubmitText"
      :initial-name="libraryDialogInitialName"
      :pending="libraryPending"
      :error="libraryDialogError"
      @submit="submitLibrary"
    />
    <QueryDialog
      v-model:open="queryOpen"
      v-model:query-text="queryText"
      v-model:retrieval-mode="retrievalMode"
      :hits="hits"
      :searching="searching"
      :library-name="currentLibrary?.name ?? '当前知识库'"
      :health="health"
      :matched-query="lastQuery"
      :asking="asking"
      :ask-result="askResult"
      :ask-error="askError"
      :ask-query="lastAskQuery"
      @search="search"
      @ask="ask"
      @open-citation="onOpenCitation"
    />
    <DocumentViewDialog
      v-model:open="viewOpen"
      :document="viewing"
      :saving="documentSaving"
      :error="documentSaveError"
      :chunks="chunks"
      :chunks-loading="chunksLoading"
      :chunks-error="chunksError"
      :initial-tab="viewInitialTab"
      :focus-chunk-index="viewFocusChunk"
      @save="saveDocument"
      @load-chunks="onLoadChunks"
    />
    <ConfirmDialog
      v-model:open="confirmReindexAllOpen"
      title="确认全部重建向量"
      :description="reindexAllDescription"
      confirm-text="重建向量"
      :pending="batchReindexing"
      @confirm="confirmReindexAll"
    />
    <ConfirmDialog
      v-model:open="confirmOpen"
      title="确认删除"
      :description="confirmDescription"
      confirm-text="删除"
      @confirm="confirmDelete"
    />
    <ConfirmDialog
      v-model:open="confirmLibraryOpen"
      title="确认删除知识库"
      :description="libraryDeleteDescription"
      confirm-text="删除"
      @confirm="confirmLibraryDelete"
    />
  </div>
</template>
