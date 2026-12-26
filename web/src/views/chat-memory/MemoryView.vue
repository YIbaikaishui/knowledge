<script setup lang="ts">
import { Brain, Pencil, Plus, RefreshCw, Search, Trash2 } from '@lucide/vue'
import { computed, onMounted, ref, watch } from 'vue'
import MemoryFormDialog from '@/components/chat-memory/MemoryFormDialog.vue'
import MemorySearchDialog from '@/components/chat-memory/MemorySearchDialog.vue'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { ConfirmDialog } from '@/components/ui/confirm-dialog'
import { Select } from '@/components/ui/select'
import { useMemories } from '@/composables/useMemories'
import { apiErrorMessage } from '@/lib/api-error'
import { formatDateTime } from '@/lib/format'
import { MEMORY_LAYERS, memoryLayerMeta } from '@/lib/memory'
import type { MemoryCreate, MemoryRead } from '@/types/memory'

const {
  memories,
  knownScopes,
  demoMode,
  loading,
  error,
  filters,
  load,
  loadHealth,
  create,
  update,
  remove,
  searchOpen,
  searchQuery,
  searchMode,
  searchScope,
  searchLayer,
  searchResults,
  searchedQuery,
  searching,
  searchError,
  runSearch,
} = useMemories()

const actionError = ref('')
const actionNotice = ref('')

const formOpen = ref(false)
const editing = ref<MemoryRead | null>(null)
const formPending = ref(false)
const formError = ref('')

const pendingDelete = ref<MemoryRead | null>(null)
const confirmOpen = ref(false)
const deleting = ref(false)

const hasFilters = computed(() => Boolean(filters.scope || filters.layer))
const deleteDescription = computed(() =>
  pendingDelete.value
    ? `将删除记忆「${pendingDelete.value.title}」，删除后列表与检索都不再命中，且不可恢复。`
    : '',
)

watch(
  () => [filters.scope, filters.layer],
  () => {
    void load()
  },
)

onMounted(() => {
  void load()
  void loadHealth()
})

function openCreate() {
  editing.value = null
  formError.value = ''
  formOpen.value = true
}

function openEdit(memory: MemoryRead) {
  editing.value = memory
  formError.value = ''
  formOpen.value = true
}

async function submitForm(payload: MemoryCreate) {
  formPending.value = true
  formError.value = ''
  actionError.value = ''
  actionNotice.value = ''
  try {
    if (editing.value) {
      const target = editing.value
      const contentChanged = payload.content !== target.content
      const updated = await update(target.id, payload)
      actionNotice.value = contentChanged
        ? `已更新记忆「${updated.title}」并重算向量`
        : `已更新记忆「${updated.title}」`
    } else {
      const created = await create(payload)
      actionNotice.value = `已写入记忆「${created.title}」`
      if (hasFilters.value) {
        // Make sure the freshly created memory is visible under the active filters.
        filters.scope = ''
        filters.layer = ''
      }
    }
    formOpen.value = false
  } catch (err) {
    formError.value = apiErrorMessage(err)
  } finally {
    formPending.value = false
  }
}

function askDelete(memory: MemoryRead) {
  pendingDelete.value = memory
  confirmOpen.value = true
}

async function confirmDelete() {
  const target = pendingDelete.value
  if (!target) {
    return
  }
  deleting.value = true
  actionError.value = ''
  actionNotice.value = ''
  try {
    await remove(target.id)
    actionNotice.value = `已删除记忆「${target.title}」`
  } catch (err) {
    actionError.value = `删除失败：${apiErrorMessage(err)}`
  } finally {
    deleting.value = false
    confirmOpen.value = false
    pendingDelete.value = null
  }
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
      v-if="actionNotice"
      class="flex shrink-0 items-center justify-between gap-2 rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-300"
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
      class="shrink-0 rounded-md border border-amber-300/60 bg-amber-50 px-3 py-2 text-sm text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-300"
      role="status"
    >
      演示模式：仅原文命中，配置真实 embedding 后生效
    </p>

    <Card class="flex min-h-0 flex-1 flex-col overflow-hidden p-0">
      <div class="flex flex-wrap items-center justify-between gap-3 border-b px-4 py-3">
        <div class="flex min-w-0 items-center gap-2.5">
          <span
            class="bg-primary/10 text-primary inline-flex size-8 shrink-0 items-center justify-center rounded-md"
          >
            <Brain class="size-4" />
          </span>
          <div class="min-w-0">
            <h1 class="text-sm font-semibold">Chat_Memory</h1>
            <p class="text-muted-foreground text-xs">
              跨会话沉淀的项目偏好、决策与原子事实：分层 L0 原始 / L1 事实 / L2 偏好·决策，支持混合检索；Claude
              Code / Codex 可通过 MCP 工具读写。
            </p>
          </div>
        </div>
        <div class="flex shrink-0 items-center gap-2">
          <Button size="sm" variant="outline" :disabled="loading" @click="load">
            <RefreshCw :class="['size-3.5', loading && 'animate-spin']" />
            刷新
          </Button>
          <Button size="sm" variant="outline" @click="searchOpen = true">
            <Search class="size-3.5" />
            检索记忆
          </Button>
          <Button size="sm" @click="openCreate">
            <Plus class="size-3.5" />
            新建记忆
          </Button>
        </div>
      </div>

      <div class="flex flex-wrap items-center gap-3 border-b px-4 py-2.5">
        <div class="flex items-center gap-1.5 text-xs">
          <label for="memory-filter-scope" class="text-muted-foreground">Scope</label>
          <Select id="memory-filter-scope" v-model="filters.scope" class="w-44">
            <option value="">全部 scope</option>
            <option v-for="item in knownScopes" :key="item" :value="item">{{ item }}</option>
          </Select>
        </div>
        <div class="flex items-center gap-1.5 text-xs">
          <label for="memory-filter-layer" class="text-muted-foreground">层级</label>
          <Select id="memory-filter-layer" v-model="filters.layer" class="w-44">
            <option value="">全部层级</option>
            <option v-for="option in MEMORY_LAYERS" :key="option.value" :value="option.value">
              {{ option.optionLabel }}
            </option>
          </Select>
        </div>
        <span class="text-muted-foreground ml-auto text-xs">
          共 {{ memories.length }} 条{{ hasFilters ? '（已筛选）' : '' }}
        </span>
      </div>

      <div class="scrollbar-thin min-h-0 flex-1 overflow-y-auto p-4">
        <p
          v-if="loading && memories.length === 0"
          class="text-muted-foreground py-12 text-center text-sm"
        >
          加载中…
        </p>
        <p
          v-else-if="!loading && memories.length === 0"
          class="text-muted-foreground py-12 text-center text-sm"
        >
          {{
            hasFilters
              ? '当前筛选条件下没有记忆，换个 scope 或层级试试。'
              : '还没有记忆。点击「新建记忆」写入第一条项目偏好、决策或原子事实，或通过 MCP 工具 save_memory 写入。'
          }}
        </p>
        <div v-else class="grid gap-3 lg:grid-cols-2" data-testid="memory-list">
          <article
            v-for="memory in memories"
            :key="memory.id"
            class="hover:border-primary/40 flex flex-col gap-2 rounded-lg border p-3 transition-colors"
            data-testid="memory-card"
          >
            <div class="flex flex-wrap items-center gap-1.5 text-xs">
              <span
                :class="[
                  'inline-flex items-center rounded-full border px-2 py-0.5 font-medium',
                  memoryLayerMeta(memory.layer).className,
                ]"
                :title="memoryLayerMeta(memory.layer).hint"
                data-testid="memory-layer"
              >
                {{ memoryLayerMeta(memory.layer).label }}
              </span>
              <span
                class="bg-primary/10 text-primary inline-flex max-w-full items-center rounded-full px-2 py-0.5 font-medium"
                data-testid="memory-scope"
              >
                <span class="truncate">{{ memory.scope }}</span>
              </span>
              <span
                v-for="tag in memory.tags"
                :key="tag"
                class="bg-muted text-muted-foreground rounded-full px-2 py-0.5"
              >
                #{{ tag }}
              </span>
              <span
                class="text-muted-foreground ml-auto whitespace-nowrap"
                :title="`更新于 ${formatDateTime(memory.updated_at)}`"
              >
                {{ formatDateTime(memory.updated_at) }}
              </span>
            </div>
            <h2 class="text-sm font-semibold break-words" data-testid="memory-title">
              {{ memory.title }}
            </h2>
            <p
              class="text-sm leading-relaxed break-words whitespace-pre-wrap"
              data-testid="memory-content"
            >
              {{ memory.content }}
            </p>
            <div class="mt-auto flex items-center gap-3 pt-1 text-xs">
              <span
                v-if="memory.source_ref"
                class="text-muted-foreground min-w-0 truncate font-mono"
                :title="`来源：${memory.source_ref}`"
              >
                来源：{{ memory.source_ref }}
              </span>
              <div class="ml-auto flex shrink-0 items-center gap-3">
                <button
                  type="button"
                  class="text-primary inline-flex cursor-pointer items-center gap-1 hover:underline"
                  data-testid="memory-edit"
                  @click="openEdit(memory)"
                >
                  <Pencil class="size-3.5" />
                  编辑
                </button>
                <button
                  type="button"
                  class="text-destructive inline-flex cursor-pointer items-center gap-1 hover:underline"
                  data-testid="memory-delete"
                  @click="askDelete(memory)"
                >
                  <Trash2 class="size-3.5" />
                  删除
                </button>
              </div>
            </div>
          </article>
        </div>
      </div>
    </Card>

    <MemoryFormDialog
      v-model:open="formOpen"
      :memory="editing"
      :scopes="knownScopes"
      :pending="formPending"
      :error="formError"
      @submit="submitForm"
    />
    <MemorySearchDialog
      v-model:open="searchOpen"
      v-model:query-text="searchQuery"
      v-model:retrieval-mode="searchMode"
      v-model:scope-filter="searchScope"
      v-model:layer-filter="searchLayer"
      :scopes="knownScopes"
      :results="searchResults"
      :searching="searching"
      :error="searchError"
      :searched-query="searchedQuery"
      @search="runSearch"
    />
    <ConfirmDialog
      v-model:open="confirmOpen"
      title="确认删除记忆"
      :description="deleteDescription"
      confirm-text="删除"
      :pending="deleting"
      @confirm="confirmDelete"
    />
  </div>
</template>
