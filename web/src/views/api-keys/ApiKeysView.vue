<script setup lang="ts">
import { KeyRound, Plus, RefreshCw, Trash2 } from '@lucide/vue'
import { computed, onMounted, ref, watch } from 'vue'
import ApiKeyCreateDialog from '@/components/api-keys/ApiKeyCreateDialog.vue'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { ConfirmDialog } from '@/components/ui/confirm-dialog'
import { useApiKeys } from '@/composables/useApiKeys'
import { apiErrorMessage } from '@/lib/api-error'
import { formatDateTime } from '@/lib/format'
import type { ApiKeyCreated, ApiKeyRead } from '@/types/api-key'

const { keys, loading, error, load, create, revoke } = useApiKeys()

const createOpen = ref(false)
const creating = ref(false)
const createError = ref('')
const createdKey = ref<ApiKeyCreated | null>(null)

const pendingRevoke = ref<ApiKeyRead | null>(null)
const confirmOpen = ref(false)
const revoking = ref(false)
const actionError = ref('')
const notice = ref('')

const revokeDescription = computed(() =>
  pendingRevoke.value
    ? `将吊销「${pendingRevoke.value.name}」（前缀 ${pendingRevoke.value.key_prefix}）。吊销后使用该 Key 的 MCP Server / 脚本会立即收到 401，且无法恢复。`
    : '',
)

watch(createOpen, (value) => {
  if (!value) {
    createdKey.value = null
  }
})

onMounted(() => {
  void load()
})

function openCreate() {
  createError.value = ''
  createdKey.value = null
  createOpen.value = true
}

async function submitCreate(name: string) {
  creating.value = true
  createError.value = ''
  notice.value = ''
  try {
    createdKey.value = await create(name)
  } catch (err) {
    createError.value = apiErrorMessage(err)
  } finally {
    creating.value = false
  }
}

function askRevoke(key: ApiKeyRead) {
  pendingRevoke.value = key
  confirmOpen.value = true
}

async function confirmRevoke() {
  const target = pendingRevoke.value
  if (!target) {
    return
  }
  revoking.value = true
  actionError.value = ''
  notice.value = ''
  try {
    await revoke(target.id)
    notice.value = `已吊销 API Key「${target.name}」，使用它的请求现在会立即返回 401。`
  } catch (err) {
    actionError.value = `吊销失败：${apiErrorMessage(err)}`
  } finally {
    revoking.value = false
    confirmOpen.value = false
    pendingRevoke.value = null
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
      v-if="notice"
      class="flex shrink-0 items-center justify-between gap-2 rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-300"
      role="status"
    >
      <span>{{ notice }}</span>
      <button
        type="button"
        class="cursor-pointer text-xs opacity-70 transition-opacity hover:opacity-100"
        aria-label="关闭提示"
        @click="notice = ''"
      >
        关闭
      </button>
    </p>

    <Card class="flex min-h-0 flex-1 flex-col overflow-hidden p-0">
      <div class="flex flex-wrap items-center justify-between gap-3 border-b px-4 py-3">
        <div class="flex min-w-0 items-center gap-2.5">
          <span
            class="bg-primary/10 text-primary inline-flex size-8 shrink-0 items-center justify-center rounded-md"
          >
            <KeyRound class="size-4" />
          </span>
          <div class="min-w-0">
            <h1 class="text-sm font-semibold">API Key</h1>
            <p class="text-muted-foreground text-xs">
              用于 MCP Server、CLI 与外部脚本访问知识库。服务端只存 SHA-256 摘要，完整 Key
              仅在创建时展示一次。
            </p>
          </div>
        </div>
        <div class="flex shrink-0 items-center gap-2">
          <Button size="sm" variant="outline" :disabled="loading" @click="load">
            <RefreshCw :class="['size-3.5', loading && 'animate-spin']" />
            刷新
          </Button>
          <Button size="sm" @click="openCreate">
            <Plus class="size-3.5" />
            创建 API Key
          </Button>
        </div>
      </div>

      <div class="scrollbar-thin min-h-0 flex-1 overflow-auto">
        <table class="w-full text-sm">
          <thead class="bg-muted/50 text-muted-foreground sticky top-0 z-10 text-xs">
            <tr>
              <th class="px-4 py-2.5 text-left font-medium">名称</th>
              <th class="px-4 py-2.5 text-left font-medium">Key 前缀</th>
              <th class="px-4 py-2.5 text-left font-medium">创建时间</th>
              <th class="px-4 py-2.5 text-left font-medium">最后使用时间</th>
              <th class="px-4 py-2.5 text-right font-medium">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="key in keys" :key="key.id" class="hover:bg-muted/30 border-t">
              <td class="px-4 py-2.5 font-medium">{{ key.name }}</td>
              <td class="px-4 py-2.5">
                <code class="bg-muted rounded px-1.5 py-0.5 font-mono text-xs"
                  >{{ key.key_prefix }}••••••••••••</code
                >
              </td>
              <td class="text-muted-foreground px-4 py-2.5 text-xs">
                {{ formatDateTime(key.created_at) }}
              </td>
              <td class="text-muted-foreground px-4 py-2.5 text-xs">
                {{ key.last_used_at ? formatDateTime(key.last_used_at) : '从未使用' }}
              </td>
              <td class="px-4 py-2.5 text-right">
                <button
                  type="button"
                  class="text-destructive inline-flex cursor-pointer items-center gap-1 text-xs hover:underline"
                  @click="askRevoke(key)"
                >
                  <Trash2 class="size-3.5" />
                  吊销
                </button>
              </td>
            </tr>
            <tr v-if="!loading && keys.length === 0">
              <td colspan="5" class="text-muted-foreground px-4 py-12 text-center text-sm">
                还没有 API Key。点击「创建 API Key」生成第一个，用于挂载 MCP Server 或调用 HTTP
                API。
              </td>
            </tr>
            <tr v-if="loading && keys.length === 0">
              <td colspan="5" class="text-muted-foreground px-4 py-12 text-center text-sm">
                加载中…
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </Card>

    <ApiKeyCreateDialog
      v-model:open="createOpen"
      :pending="creating"
      :error="createError"
      :created="createdKey"
      @submit="submitCreate"
    />
    <ConfirmDialog
      v-model:open="confirmOpen"
      title="确认吊销 API Key"
      :description="revokeDescription"
      confirm-text="吊销"
      :pending="revoking"
      @confirm="confirmRevoke"
    />
  </div>
</template>
