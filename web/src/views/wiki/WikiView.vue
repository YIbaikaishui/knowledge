<script setup lang="ts">
import { Eye, Plus, Search, Trash2, Upload } from '@lucide/vue'
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { ProSearchField, ProTable, type ProColumn } from '@/components/pro-table'
import { Badge } from '@/components/ui/badge'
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
import type { DocumentRead } from '@/types/wiki'

type DocumentRow = DocumentRead & { chars: number }

const {
  libraries,
  documents,
  health,
  demoMode,
  selectedLibraryId,
  hits,
  queryText,
  loading,
  searching,
  error,
  load,
  selectLibrary,
  createLibrary,
  ingest,
  removeDocument,
  search,
} = useWiki()

const columns: ProColumn[] = [
  { key: 'title', title: '文档标题', sortable: true, primary: true },
  { key: 'status', title: '状态', width: '120px', align: 'center' },
  { key: 'chars', title: '字符数', width: '120px', align: 'right', sortable: true },
  { key: 'created_at', title: '创建时间', width: '190px', sortable: true, primary: true },
  { key: 'actions', title: '操作', width: '150px', align: 'center', hideable: false },
]

/** Draft values live in the search form; `applied` is what the table filters on. */
const draft = reactive({ libraryId: null as number | null, title: '', status: '' })
const applied = reactive({ title: '', status: '' })

const selected = ref<(string | number)[]>([])
const actionError = ref('')
const ingestOpen = ref(false)
const queryOpen = ref(false)
const libraryOpen = ref(false)
const viewing = ref<DocumentRead | null>(null)
const viewOpen = ref(false)
const pendingDelete = ref<number[]>([])
const confirmOpen = ref(false)

const currentLibrary = computed(() =>
  libraries.value.find((library) => library.id === selectedLibraryId.value),
)

const rows = computed<DocumentRow[]>(() =>
  documents.value
    .filter((document) => {
      const keyword = applied.title.toLowerCase()
      const titleMatches = !keyword || document.title.toLowerCase().includes(keyword)
      const statusMatches = !applied.status || document.status === applied.status
      return titleMatches && statusMatches
    })
    .map((document) => ({ ...document, chars: document.content.length })),
)

const confirmDescription = computed(() =>
  pendingDelete.value.length > 1
    ? `将删除 ${pendingDelete.value.length} 篇文档及其全部切片，此操作不可撤销。`
    : '将删除该文档及其全部切片，此操作不可撤销。',
)

watch(selectedLibraryId, (id) => {
  draft.libraryId = id
  selected.value = []
})

onMounted(() => {
  void load()
})

async function run(action: () => Promise<void>) {
  actionError.value = ''
  try {
    await action()
  } catch (err) {
    actionError.value = apiErrorMessage(err)
  }
}

async function onSearch() {
  if (draft.libraryId !== null && draft.libraryId !== selectedLibraryId.value) {
    await run(() => selectLibrary(draft.libraryId as number))
  }
  applied.title = draft.title.trim()
  applied.status = draft.status
}

async function onReset() {
  draft.title = ''
  draft.status = ''
  applied.title = ''
  applied.status = ''
  if (draft.libraryId !== selectedLibraryId.value && selectedLibraryId.value !== null) {
    draft.libraryId = selectedLibraryId.value
  }
  await run(load)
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
  })
  pendingDelete.value = []
}

function openView(document: DocumentRead) {
  viewing.value = document
  viewOpen.value = true
}

function preview(content: string) {
  const trimmed = content.trim()
  return trimmed.length > 400 ? `${trimmed.slice(0, 400)}…` : trimmed
}
</script>

<template>
  <div class="flex h-full min-h-0 flex-col gap-3">
    <p
      v-if="error || actionError"
      class="border-destructive/30 bg-destructive/5 text-destructive shrink-0 rounded-md border px-3 py-2 text-sm"
      role="alert"
    >
      {{ actionError || error }}
    </p>

    <p
      v-if="demoMode"
      class="shrink-0 rounded-md border border-amber-300/60 bg-amber-50 px-3 py-2 text-sm text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-300"
      role="status"
    >
      演示模式：仅原文命中，配置真实 embedding 后生效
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
          <Input id="filter-title" v-model="draft.title" class="h-8" placeholder="请输入" />
        </ProSearchField>
        <ProSearchField label="状态" for="filter-status">
          <Select id="filter-status" v-model="draft.status">
            <option value="">全部</option>
            <option value="ready">就绪</option>
            <option value="failed">失败</option>
          </Select>
        </ProSearchField>
      </template>

      <template #toolbar>
        <Button size="sm" @click="ingestOpen = true">
          <Upload class="size-3.5" />
          导入文档
        </Button>
        <Button size="sm" variant="outline" @click="queryOpen = true">
          <Search class="size-3.5" />
          检索知识库
        </Button>
        <Button size="sm" variant="outline" @click="libraryOpen = true">
          <Plus class="size-3.5" />
          新建知识库
        </Button>
        <Button
          size="sm"
          variant="outline"
          class="text-destructive"
          :disabled="selected.length === 0"
          @click="askDelete(selected.map(Number))"
        >
          <Trash2 class="size-3.5" />
          批量删除{{ selected.length ? `（${selected.length}）` : '' }}
        </Button>
      </template>

      <template #cell-status="{ row }">
        <Badge :variant="row.status === 'ready' ? 'success' : 'destructive'">
          {{ row.status === 'ready' ? '就绪' : '失败' }}
        </Badge>
      </template>

      <template #cell-chars="{ row }">
        {{ formatNumber(row.chars) }}
      </template>

      <template #cell-created_at="{ row }">
        {{ formatDateTime(row.created_at) }}
      </template>

      <template #cell-actions="{ row }">
        <div class="flex items-center justify-center gap-3">
          <button
            type="button"
            class="text-primary inline-flex cursor-pointer items-center gap-1 text-xs hover:underline"
            @click="openView(row)"
          >
            <Eye class="size-3.5" />
            查看
          </button>
          <button
            type="button"
            class="text-destructive inline-flex cursor-pointer items-center gap-1 text-xs hover:underline"
            @click="askDelete([row.id])"
          >
            <Trash2 class="size-3.5" />
            删除
          </button>
        </div>
      </template>

      <template #expand="{ row }">
        <p v-if="row.error" class="text-destructive mb-2 text-xs">入库失败：{{ row.error }}</p>
        <p class="text-muted-foreground text-xs leading-relaxed whitespace-pre-wrap">
          {{ preview(row.content) }}
        </p>
      </template>
    </ProTable>

    <IngestDialog
      v-model:open="ingestOpen"
      @submit="(payload) => run(() => ingest(payload.title, payload.content))"
    />
    <LibraryCreateDialog
      v-model:open="libraryOpen"
      @submit="(name) => run(() => createLibrary(name))"
    />
    <QueryDialog
      v-model:open="queryOpen"
      v-model:query-text="queryText"
      :hits="hits"
      :searching="searching"
      :library-name="currentLibrary?.name ?? '当前知识库'"
      :health="health"
      @search="search"
    />
    <DocumentViewDialog v-model:open="viewOpen" :document="viewing" />
    <ConfirmDialog
      v-model:open="confirmOpen"
      title="确认删除"
      :description="confirmDescription"
      confirm-text="删除"
      @confirm="confirmDelete"
    />
  </div>
</template>
